import json
from pathlib import Path

import pytest

from jobsearch.config import load_config
from jobsearch.hr import evaluate, monthly_salary, normalize_feed, score_job, snapshot, workweek
from jobsearch.models import Job

CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"


@pytest.fixture
def config(tmp_path):
    loaded = load_config(CONFIG)
    loaded.raw["hr"]["snapshot"] = str(tmp_path / "jobs.json")
    return loaded


def posting(title="HR Recruiter", location="Delhi", description="", salary="", company="Test Employer"):
    return Job("test", title, company, f"https://example.com/{company.replace(' ', '-')}", location,
               description, salary=salary)


@pytest.mark.parametrize("name,area", [
    ("New Delhi, India", "Delhi"), ("Greater Noida, Delhi NCR", "Noida"),
    ("Gurugram, Haryana, India", "Gurgaon"), ("Ghaziabad, Delhi NCR", "Nearby NCR"),
    ("Delhi NCR", "Nearby NCR"), ("Faridabad, Haryana", "Nearby NCR"),
    ("Remote, India", "Remote"), ("Pune, India", None),
    ("India", "Location Unspecified"), ("", "Location Unspecified"),
    ("Not specified", "Location Unspecified"), ("Remote, Canada", None),
    ("Hybrid, Noida", "Noida"), ("Remote, Gurugram", "Remote"),
])
def test_location(config, name, area):
    row = evaluate(posting(location=name), config)
    assert (row and row["region"]) == area


def test_all_requested_roles_and_aliases(config):
    assert len(config.search.keyword_clusters) == 20
    for title in config.search.keyword_clusters:
        assert evaluate(posting(title=title), config)["role"] == title
    assert evaluate(posting(title="Talent Acquisition Coordinator"), config)["role"] == "Recruitment Coordinator"
    assert evaluate(posting(title="EAP Counselor"), config)["role"] == "EAP Counsellor"
    assert evaluate(posting(title="EAP Counselor"), config)["role_family"] == "Counselling & Wellbeing"
    assert evaluate(posting(title="Software Engineer", description="Work with the HR Recruiter"), config) is None


@pytest.mark.parametrize("value,basis,low,high", [
    ("₹45,000–₹55,000 per month in hand", "take-home", 45000, 55000),
    ("CTC 4.2–6 lakh per annum", "advertised", 35000, 50000),
    ("Up to INR 45,000 monthly", "advertised", None, 45000),
    ("From Rs. 50k per month take-home", "take-home", 50000, None),
    ("Net salary 420001 INR yearly", "take-home", 35000.08, 35000.08),
    ("₹51,000 p.m. after deductions", "take-home", 51000, 51000),
])
def test_monthly_inr(value, basis, low, high):
    assert monthly_salary(value) == {"basis": basis, "min": low, "max": high}


@pytest.mark.parametrize("value", [
    "Expected salary", "₹40,000", "USD 45,000 per year", "₹10,000 per week",
    "CTC: Up to ₹3,00,000 LPA", "Estimated salary INR 50,000 monthly", "CTC INR 50k per month and INR 39k in hand",
])
def test_ambiguous_or_non_monthly_salary(value):
    assert monthly_salary(value) is None


def test_strict_threshold_and_workweek(config):
    for description in [
        "Take-home ₹35,000/month", "Salary ₹30,000 to ₹35,000/month",
        "₹49,999/month in hand. Monday to Saturday",
        "₹60,000/month CTC. Six days working",
        "₹33,000–₹45,000/month in hand. 5 working days",
    ]:
        assert evaluate(posting(description=description), config) is None
    row = evaluate(posting(description="Take-home ₹50,000/month. Six days a week"), config)
    assert row["working_days"] == 6 and row["pay_confirmed"]
    assert not evaluate(posting(salary="₹80,000/month gross"), config)["pay_confirmed"]
    assert evaluate(posting(), config)["pay"] is None
    assert workweek("5.5 days working")[0] is None
    assert workweek("Monday to Friday, alternate Saturdays")[0] is None


def test_snapshot_rank_and_preserve_on_failure(config):
    jobs = [
        posting(description="In hand ₹65,000/month. Monday to Saturday", company="Six"),
        posting(description="Salary ₹65,000/month gross", company="Unknown"),
        posting(description="Monday to Friday", company="Five"),
        posting(description="Monday to Friday. In hand ₹38,000/month", company="Confirmed"),
    ]
    path = snapshot(jobs, config)
    data = json.loads(path.read_text())
    assert [job["company"] for job in data["jobs"]] == ["Confirmed", "Six", "Unknown", "Five"]
    assert snapshot([], config) is None
    assert json.loads(path.read_text()) == data


@pytest.mark.parametrize("statement,expected", [
    ("Freshers welcome", (0, None, "under-one")),
    ("Experience: 6 months to 1 year", (.5, 1, "under-one")),
    ("1+ years of experience", (1, None, "one")),
    ("Experience: 1–3 years", (1, 3, "one")),
    ("Experience: 1.5 years", (1.5, None, "one-to-two")),
    ("Minimum 2 years of experience", (2, None, "one-to-two")),
    ("Experience: 2 to 5 years", None),
    ("2-4 years of experience required", None),
    ("At least 3 years of experience", None),
    ("Experience: two to five years", None),
    ("More than two years of experience", None),
    ("At least one year of experience", (1, None, "one")),
    ("Preferred experience: 3 years", (None, None, "unknown")),
    ("Our company has 25 years of experience", (None, None, "unknown")),
    ("Freshers welcome. At least 3 years of experience required", None),
])
def test_experience_eligibility(config, statement, expected):
    row = evaluate(posting(description=statement), config)
    assert (row and (row["experience"], row["experience_max"], row["experience_band"])) == expected


def test_transferable_background(config):
    assert evaluate(posting(description="Must have 1 year of experience in recruitment."), config) is None
    assert evaluate(posting(description="Must have 1 year of experience in recruitment or psychology."), config)
    assert evaluate(posting(description="1 year of experience in recruitment preferred."), config)


def test_structured_experience_and_legacy_snapshots(config):
    job = posting()
    job.reported_experience = "2-4 Yrs"
    assert evaluate(job, config) is None
    old = evaluate(posting(title="Remote HR Recruiter"), config)
    old.pop("experience_band")
    old.pop("experience_max")
    old["experience"] = 2
    old["url"] = "https://www.naukri.com/job-listings-hr-recruiter-2-to-5-years-123"
    assert normalize_feed({"jobs": [old]}, config)["jobs"] == []


def test_remote_and_missing_location(config):
    remote = posting(location="", description="Work Location: Remote")
    assert evaluate(remote, config)["region"] == "Remote"
    remote.description = "Fully remote. Must be based in Canada."
    assert evaluate(remote, config) is None
    assert evaluate(posting(title="Remote Recruiter", location="Hybrid, Gurugram"), config)["region"] == "Gurgaon"
    assert evaluate(posting(title="HR Executive in Delhi", location=""), config)["region"] == "Delhi"


def test_experience_orders_within_workweek(config):
    jobs = [
        posting(description="Workweek: 5 days. Minimum 2 years of experience.", company="Two"),
        posting(description="Workweek: 5 days. Experience: 1 year.", company="One"),
    ]
    assert [job["company"] for job in json.loads(snapshot(jobs, config).read_text())["jobs"]] == ["One", "Two"]


@pytest.mark.parametrize("title", ["Senior HR Recruiter", "HR Recruiter (SENIOR)", "Sr. Talent Acquisition Executive"])
def test_senior_titles_removed_from_new_and_published_rows(config, title):
    assert evaluate(posting(title=title), config) is None
    row = evaluate(posting(), config)
    row["title"] = title
    assert normalize_feed({"jobs": [row]}, config)["jobs"] == []


def test_score_rewards_pay_workweek_experience_and_location(config):
    base = evaluate(posting(description="In hand ₹40,000/month. Monday to Friday. 1 year of experience."), config)
    assert base["score_breakdown"] == {"pay": 26, "workweek": 25, "experience": 20, "location": 12}
    assert base["score"] == 83
    assert score_job({**base, "pay": {"min": 65000, "max": 65000, "basis": "take-home"}}, 40000)["score"] > 83
    assert score_job({**base, "pay": {"min": 40000, "max": 40000, "basis": "advertised"}}, 40000)["score"] < 83
    assert score_job({**base, "working_days": 6}, 40000)["score"] < 83
    assert score_job({**base, "experience": 2}, 40000)["score"] < 83
    regions = ["Remote", "Delhi", "Gurgaon", "Noida", "Nearby NCR", "Location Unspecified"]
    assert [score_job({**base, "region": region}, 40000)["score_breakdown"]["location"] for region in regions] == [15, 12, 9, 6, 3, 0]


def test_partial_source_preserves_pay_and_schedule(config):
    existing = posting(description="In hand ₹45,000/month. Monday to Friday. 1 year of experience.")
    snapshot([existing], config)
    current = posting()
    current.summary_only = True
    path = snapshot([current], config)
    row = json.loads(path.read_text())["jobs"][0]
    assert row["working_days"] == 5 and row["pay_confirmed"] and row["experience"] == 1


def test_posting_timeline_prefers_recency_and_uses_score_for_ties(config):
    from datetime import datetime, timedelta, timezone

    from jobsearch.sources.base import posting_fields

    today = datetime.now(timezone.utc).date()
    old = (today - timedelta(days=1)).isoformat()
    day = today.isoformat()
    jobs = [
        Job("test", "HR Recruiter", "Undated", "https://example.com/none", "Delhi", salary="in hand ₹70,000/month"),
        Job("test", "HR Recruiter", "Undated low", "https://example.com/none-low", "Delhi"),
        Job("test", "HR Recruiter", "Older", "https://example.com/old", "Delhi", salary="in hand ₹90,000/month",
            **posting_fields(f"{old}T16:00:00Z")),
        Job("test", "HR Recruiter", "Calendar day", "https://example.com/day", "Delhi", salary="in hand ₹60,000/month",
            **posting_fields(day, estimated=True)),
        Job("test", "HR Recruiter", "Same time low", "https://example.com/low", "Delhi",
            **posting_fields(f"{day}T03:00:00Z")),
        Job("test", "HR Recruiter", "Same time high", "https://example.com/high", "Delhi",
            salary="in hand ₹45,000/month", **posting_fields(f"{day}T08:30:00+05:30")),
    ]
    data = json.loads(snapshot(jobs, config).read_text())
    rows = data["jobs"]
    assert [row["company"] for row in rows] == [
        "Same time high", "Same time low", "Calendar day", "Older", "Undated", "Undated low",
    ]
    assert rows[0]["posted_at"] == rows[1]["posted_at"] == f"{day}T08:30:00.000+05:30"
    assert rows[2]["posted_at"] == day and rows[2]["posted_at_estimated"]
    assert rows[-1]["posted_at"] == ""
    assert normalize_feed(data, config)["jobs"] == rows
    assert not posting_fields("December 2026")
    assert posting_fields(f"{day}T08:00:30")["posted_date_only"]


def test_jooble_update_from_old_snapshot_is_removed(config):
    row = evaluate(posting(), config)
    row.update(source="jooble", posted_at="2026-12-12")
    row.pop("posted_at_estimated")
    row["evidence"]["posted_at"] = {"text": "2026-12-12"}
    refreshed = normalize_feed({"jobs": [row]}, config)["jobs"][0]
    assert not refreshed["posted_at"]
    assert "posted_at" not in refreshed["evidence"]
