import json
from pathlib import Path

import pytest

from jobsearch.config import load_config
from jobsearch.hr import evaluate, monthly_salary, snapshot, workweek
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
    ("Remote, India", None), ("Pune, India", None), ("India", None), ("", None),
])
def test_location(config, name, area):
    row = evaluate(posting(location=name), config)
    assert (row and row["region"]) == area


def test_all_requested_roles_and_aliases(config):
    assert len(config.search.keyword_clusters) == 20
    for title in config.search.keyword_clusters:
        assert evaluate(posting(title=title), config)["role"] == title
    assert evaluate(posting(title="Senior Talent Acquisition Coordinator"), config)["role"] == "Recruitment Coordinator"
    assert evaluate(posting(title="EAP Counselor"), config)["role"] == "EAP Counsellor"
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
    assert [job["company"] for job in data["jobs"]] == ["Confirmed", "Five", "Unknown", "Six"]
    assert snapshot([], config) is None
    assert json.loads(path.read_text()) == data
