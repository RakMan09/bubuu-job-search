"""Guards the legacy counselling profile against noise-title regressions."""

from pathlib import Path

import pytest

from jobsearch.config import load_config
from jobsearch.models import Job
from jobsearch.scoring import keep, score_job

CONFIG = Path(__file__).resolve().parent.parent / "config.counselling.yaml"

NOISE = [
    "Senior Travel Counselor",
    "Financial Counsellor",
    "Trade & Fx Counsellor",
    "Debt Counsellor",
    "Admission Counsellor",
    "Admissions Counsellor",
    "Study Abroad Counsellor",
    "Assistant Vice President, Investment Counsellor",
    # Tried reopening these broadly on request; live data showed they're
    # overwhelmingly edtech course-sales telecalling, so reverted to excluded.
    "Educational Counsellor (Work from Home)",
    "Educational Counselor",
    "Academic Counsellor",
    "Career Counsellor",
    "Student Counsellor",
    "College Counsellor",
    "Enrollment Counsellor",
    "Course Counselor",
    "Program Counsellor",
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
    # Companion / mental-health-advisor / sex-therapist roles found via real
    # applications (getcompanion.in, iDare, RxMen-style titles) added on request.
    "Happiness Executive",
    "Mental Health Advisor",
    "Sex Therapist",
    # Legitimate student-mentorship counselling (NOT edtech-sales/admissions,
    # which stays in NOISE above) reopened on request — narrowed to just this
    # literal title after "academic/career/student counsellor" proved noisy.
    "Junior Counsellor",
    # Broad/low-priority student-support net, added on request.
    "Student Success Specialist",
    "Student Care Executive",
]


@pytest.fixture(scope="module")
def search():
    return load_config(CONFIG).search


@pytest.mark.parametrize("title", NOISE)
def test_noise_titles_are_excluded(search, title):
    job = Job(source="s", title=title, company="c", url="u", location="Delhi, India")
    score_job(job, search)
    assert not keep(job, search), f"{title!r} should be excluded"


@pytest.mark.parametrize("title", KEEP)
def test_target_titles_are_kept(search, title):
    job = Job(source="s", title=title, company="c", url="u", location="Delhi, India")
    score_job(job, search)
    assert keep(job, search), f"{title!r} should be kept"
