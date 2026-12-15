import json
from pathlib import Path

from jobsearch.config import load_config
from jobsearch.employer_schema import apply_posting, parse_posting
from jobsearch.employer_watch import REGISTRY, collect
from jobsearch.hr import evaluate, snapshot
from jobsearch.models import Job

CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"


def test_schema_fields_take_precedence_with_evidence():
    config = load_config(CONFIG)
    job = Job("lever:test", "HR Recruiter", "Employer", "https://jobs.lever.co/test/abc",
              "Delhi", "Workweek: 6 days. Salary INR 60,000 monthly.")
    posting = {
        "@type": "JobPosting", "jobLocationType": "TELECOMMUTE",
        "applicantLocationRequirements": {"@type": "Country", "name": "India"},
        "baseSalary": {"currency": "INR", "value": {"minValue": 480000, "maxValue": 720000, "unitText": "YEAR"}},
        "experienceRequirements": {"monthsOfExperience": 12},
        "workHours": "Monday to Friday",
        "employmentType": "FULL_TIME",
    }
    html = '<script type="application/ld+json">' + json.dumps({"@graph": [posting]}) + "</script>"
    assert apply_posting(job, parse_posting(html))
    row = evaluate(job, config)
    assert row["region"] == "Remote" and row["experience"] == 1 and row["working_days"] == 5
    assert row["pay"] == {"basis": "advertised", "min": 40000.0, "max": 60000.0}
    assert row["evidence"]["pay"]["kind"] == "Employer structured data"
    assert row["evidence"]["workweek"]["text"] == "Monday to Friday"
    assert row["evidence"]["experience"]["url"] == job.url
    assert row["employment_type"] == "Full Time"


def test_watch_scope_and_detail_cache(tmp_path, monkeypatch):
    config = load_config(CONFIG)
    config.raw["employer_watchlist"] = {
        "cache": str(tmp_path / "watch.sqlite"),
        "detail_requests_per_scan": 1,
        "employers": [
            {"name": "A", "url": "https://jobs.lever.co/test", "category": "HR", "provider": "lever",
             "board": "test", "detail_schema": True},
            {"name": "B", "url": "https://example.com/careers", "category": "HR"},
        ],
    }
    def feed(*_):
        return [
            Job("lever:test", "HR Recruiter", "test", "https://jobs.lever.co/test/a", "Remote, India", remote=True),
            Job("lever:test", "HR Recruiter", "test", "https://jobs.lever.co/test/b", "Remote, Malaysia", remote=True),
        ]

    calls = []
    monkeypatch.setitem(REGISTRY, "lever", feed)
    monkeypatch.setattr("jobsearch.employer_schema.get_posting", lambda url, _: calls.append(url) or {
        "experienceRequirements": {"monthsOfExperience": 12},
    })
    first, report = collect(config)
    second, _ = collect(config)
    assert [job.employer_watch for job in first] == ["A"]
    assert second[0].reported_experience == "Minimum 12 months of experience"
    assert calls == ["https://jobs.lever.co/test/a"]
    assert [(entry["status"], entry["listings"]) for entry in report] == [("checked", 2), ("manual", 0)]


def test_direct_url_keeps_confirmed_pay_from_same_opening(tmp_path):
    config = load_config(CONFIG)
    config.raw["hr"]["snapshot"] = str(tmp_path / "jobs.json")
    official = Job("lever:test", "HR Recruiter", "Employer", "https://jobs.lever.co/test/abc", "Delhi",
                   "Monday to Friday.", employer_watch="Employer")
    portal = Job("indeed", "HR Recruiter", "Employer Pvt Ltd", "https://example.com/abc", "Delhi",
                 "Take-home INR 45,000 per month. One year of experience required.")
    path = snapshot([official, portal], config)
    rows = json.loads(path.read_text())["jobs"]
    assert len(rows) == 1 and rows[0]["url"] == official.url
    assert rows[0]["pay_confirmed"] and rows[0]["working_days"] == 5
    assert rows[0]["evidence"]["pay"]["url"] == portal.url
    assert rows[0]["evidence"]["experience"]["url"] == portal.url


def test_linkedin_link_wins_over_naukri_with_richer_pay(tmp_path):
    config = load_config(CONFIG)
    config.raw["hr"]["snapshot"] = str(tmp_path / "jobs.json")
    linkedin = Job("jobspy:linkedin", "HR Recruiter", "Employer", "https://www.linkedin.com/jobs/view/123", "Delhi")
    naukri = Job("jobspy:naukri", "HR Recruiter", "Employer Pvt Ltd", "https://www.naukri.com/job-listings-123",
                 "Delhi", "Take-home INR 45,000 per month. One year of experience required.")
    path = snapshot([naukri, linkedin], config)
    rows = json.loads(path.read_text())["jobs"]
    assert len(rows) == 1 and rows[0]["source"] == "linkedin"
    assert rows[0]["url"] == linkedin.url and rows[0]["pay_confirmed"]
    assert rows[0]["evidence"]["pay"]["url"] == naukri.url


def test_staffing_board_fetches_india_and_screens_with_posting_details(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    from jobsearch.sources import smartrecruiters

    config = load_config(CONFIG)
    config.raw["employer_watchlist"] = {
        "cache": str(tmp_path / "staffing.sqlite"),
        "max_age_days": 30,
        "detail_requests_per_scan": 2,
        "employers": [{"name": "Staffing Agency", "url": "https://jobs.smartrecruiters.com/StaffingAgency",
                       "category": "Staffing", "provider": "smartrecruiters", "board": "StaffingAgency"}],
    }
    config.raw["hr"]["snapshot"] = str(tmp_path / "jobs.json")
    released = datetime.now(timezone.utc).isoformat()
    listings = [
        {"id": "1", "name": "HR Recruiter", "releasedDate": released,
         "location": {"fullLocation": "Delhi, India"}, "typeOfEmployment": {"label": "Full-time"}},
        {"id": "2", "name": "HR Executive", "releasedDate": released, "location": {"fullLocation": "Noida, India"}},
        {"id": "3", "name": "HR Recruiter", "releasedDate": released, "location": {"fullLocation": "Pune, India"}},
    ]
    calls = []

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def json(self):
            return self.payload

    def api(url, params=None):
        calls.append((url, params))
        if params:
            assert params["country"] == "in" and params["destination"] == "PUBLIC"
            return Response({"content": listings})
        posting_id = url.rsplit("/", 1)[-1]
        description = "Minimum 1 year of experience." if posting_id == "1" else "Minimum 5 years of experience."
        return Response({"id": posting_id, "active": True,
                         "jobAd": {"sections": {"qualifications": {"text": description}}}})

    monkeypatch.setattr(smartrecruiters, "http_get", api)
    jobs, reports = collect(config)
    assert reports[0]["status"] == "checked" and reports[0]["listings"] == 3
    path = snapshot(jobs, config, reports)
    rows = json.loads(path.read_text())["jobs"]
    assert [(row["title"], row["experience"], row["employment_type"]) for row in rows] == [
        ("HR Recruiter", 1, "Full-time"),
    ]
    assert rows[0]["region"] == "Delhi" and "T" in rows[0]["posted_at"]
    collect(config)
    assert len(calls) == 4
    assert not any(url.endswith("/3") for url, _ in calls)
