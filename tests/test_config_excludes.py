"""Guards the live config.yaml against noise-title regressions."""

from pathlib import Path

import pytest

from jobsearch.config import load_config
from jobsearch.models import Job
from jobsearch.scoring import keep, score_job

CONFIG = Path(__file__).resolve().parent.parent / "config.yaml"

NOISE = [
    "Educational Counsellor (Work from Home)",
    "Educational Counselor",
    "Senior Travel Counselor",
    "Financial Counsellor",
    "Trade & Fx Counsellor",
    "Debt Counsellor",
    "Admission Counsellor",
]
KEEP = [
    "Affiliate EAP Counsellor",
    "School Counsellor",
    "Counselling Psychologist",
    "Clinical Psychologist",
    "Relationship Counsellor",
    # People / L&D / programs / coaching roles added on request
    "Employee Engagement Specialist",
    "Learning & Development Executive",
    "L&D Associate",
    "Instructional Designer",
    "Programme Officer",
    "Public Health Associate",
    "Health Coach",
    "Wellbeing Coach",
]


@pytest.fixture(scope="module")
def search():
    return load_config(CONFIG).search


@pytest.mark.parametrize("title", NOISE)
def test_noise_titles_are_excluded(search, title):
    job = Job(source="s", title=title, company="c", url="u", location="Bengaluru, India")
    score_job(job, search)
    assert not keep(job, search), f"{title!r} should be excluded"


@pytest.mark.parametrize("title", KEEP)
def test_target_titles_are_kept(search, title):
    job = Job(source="s", title=title, company="c", url="u", location="Bengaluru, India")
    score_job(job, search)
    assert keep(job, search), f"{title!r} should be kept"
