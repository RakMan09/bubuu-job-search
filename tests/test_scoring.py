from datetime import datetime, timedelta, timezone

import pytest

from jobsearch.config import SearchConfig
from jobsearch.models import Job
from jobsearch.scoring import (
    build_rationale,
    keep,
    location_match,
    match_level,
    min_required_experience,
    region_of,
    score_job,
)


def make_search():
    return SearchConfig(
        keyword_clusters={
            "clinical": ["counselling psychologist", "psychotherapist", "counsellor", "counselor"],
            "corporate_wellness": ["employee wellbeing", "EAP counsellor"],
            "sexual_health": ["sexual health", "psychosexual therapist"],
        },
        locations=["Bangalore", "Bengaluru", "India"],
        exclude_keywords=["admission", "academic counsellor", "business development"],
        remote_ok=True,
        min_score=20,
    )


def test_title_match_scores_high_and_is_kept():
    search = make_search()
    job = Job(
        source="t",
        title="Counselling Psychologist",
        company="Amaha",
        url="http://x",
        location="Bangalore, India",
    )
    score_job(job, search)
    assert "clinical" in job.matched_clusters
    assert job.location_ok
    assert 30 <= job.score <= 100
    assert keep(job, search)


def test_score_is_always_within_0_100():
    search = make_search()
    # A title packed with keywords from multiple clusters must still clamp to 100.
    job = Job(
        source="t",
        title="Counselling Psychologist Psychotherapist EAP Counsellor Sexual Health",
        company="c",
        url="u",
        location="Bengaluru, India",
        description="employee wellbeing psychosexual therapist counsellor",
    )
    score_job(job, search)
    assert 0 <= job.score <= 100
    assert job.score == 100


def test_multi_cluster_scores_higher_than_single_keyword():
    search = make_search()
    eap = Job(source="t", title="EAP Counsellor", company="c", url="u", location="Bengaluru")
    single = Job(source="t", title="Counsellor", company="c", url="u", location="Bengaluru")
    score_job(eap, search)
    score_job(single, search)
    assert eap.score > single.score
    assert 0 <= single.score <= 100 and 0 <= eap.score <= 100


def test_description_only_match_dropped_when_title_required():
    search = make_search()  # require_title_match defaults to True
    job = Job(
        source="t",
        title="VP Engineering",
        company="TechCo",
        url="u",
        location="Bengaluru",
        description="We deeply care about employee wellbeing and psychotherapist support.",
    )
    score_job(job, search)
    assert job.matched_clusters  # matched via description
    assert not job.title_matched
    assert not keep(job, search)  # ...but dropped because title has no keyword


def test_description_only_match_kept_when_title_not_required():
    search = make_search()
    search.require_title_match = False
    job = Job(
        source="t",
        title="Data Analyst",
        company="c",
        url="u",
        location="Bengaluru",
        description="Support employee wellbeing programs.",
    )
    score_job(job, search)
    assert keep(job, search)


def test_title_match_flag_set_for_on_target_title():
    search = make_search()
    job = Job(source="t", title="Counselling Psychologist", company="c", url="u", location="Bengaluru")
    score_job(job, search)
    assert job.title_matched


def test_technical_role_dropped_even_with_matching_title():
    search = make_search()
    search.keyword_clusters["corporate_wellness"] = ["wellness consultant", "employee wellbeing"]
    job = Job(
        source="t",
        title="Wellness Consultant",
        company="c",
        url="u",
        location="Bengaluru",
        description="Build SQL data pipelines in Python for analytics dashboards.",
    )
    score_job(job, search)
    assert job.title_matched
    assert job.technical
    assert not keep(job, search)


def test_recent_posting_scores_higher():
    search = make_search()
    now = datetime.now(timezone.utc)
    fresh = Job(source="t", title="Counsellor", company="c", url="u", location="Bengaluru", posted_at=now)
    old = Job(source="t", title="Counsellor", company="c", url="u", location="Bengaluru", posted_at=now - timedelta(days=20))
    score_job(fresh, search)
    score_job(old, search)
    assert fresh.score > old.score


def test_match_level_bands():
    assert match_level(80) == "High"
    assert match_level(65) == "High"
    assert match_level(50) == "Medium"
    assert match_level(44) == "Low"


def _regions_search():
    return SearchConfig(
        keyword_clusters={"clinical": ["counsellor", "psychologist"]},
        locations=["Bangalore", "Bengaluru", "Delhi", "Noida", "Gurgaon", "Gurugram", "India"],
        regions={
            "Bangalore": ["bangalore", "bengaluru", "karnataka", "ka"],
            "Delhi NCR": ["noida", "gurugram", "gurgaon", "ghaziabad", "faridabad", "ncr", "delhi ncr"],
            "Delhi": ["delhi", "new delhi"],
        },
    )


@pytest.mark.parametrize("location,expected", [
    ("Bengaluru, Karnataka, India", "Bangalore"),
    ("KA, IN", "Bangalore"),
    ("New Delhi, Delhi, India", "Delhi"),
    ("Delhi", "Delhi"),
    ("Noida, Uttar Pradesh", "Delhi NCR"),
    ("Gurugram, Haryana", "Delhi NCR"),
    ("Gurgaon", "Delhi NCR"),
    ("Delhi NCR", "Delhi NCR"),
    ("Mumbai, Maharashtra", "Other"),
])
def test_region_assignment(location, expected):
    search = _regions_search()
    job = Job(source="s", title="Counsellor", company="c", url="u", location=location)
    assert region_of(job, search) == expected


def test_delhi_ncr_cities_are_kept():
    search = _regions_search()
    for loc in ["New Delhi, India", "Noida, Uttar Pradesh", "Gurugram, Haryana"]:
        job = Job(source="s", title="Counsellor", company="c", url="u", location=loc)
        score_job(job, search)
        assert keep(job, search), loc


def test_regions_only_drops_other_cities():
    search = _regions_search()
    search.regions_only = True
    # Far Indian cities match the broad "India" location but are region "Other".
    for loc in ["Meerut, Uttar Pradesh, India", "Pune, Maharashtra, India"]:
        job = Job(source="s", title="Counsellor", company="c", url="u", location=loc)
        score_job(job, search)
        assert job.region == "Other"
        assert not keep(job, search), loc
    # Target regions and remote still pass.
    for loc, remote in [("Bengaluru, India", False), ("Delhi, India", False), ("India", True)]:
        job = Job(source="s", title="Counsellor", company="c", url="u", location=loc, remote=remote)
        score_job(job, search)
        assert keep(job, search), loc


def test_bare_country_location_kept_when_regions_only():
    # A posting listing only "India" (no city/state at all — common for
    # affiliate/network-style roles) shouldn't be lumped in with known-other-
    # city postings; it might well be in a target city.
    search = _regions_search()
    search.regions_only = True
    job = Job(source="s", title="Counsellor", company="c", url="u", location="India", remote=False)
    score_job(job, search)
    assert job.region == "India (unspecified)"
    assert keep(job, search)


@pytest.mark.parametrize("text,expected", [
    ("Minimum 3 years of experience required", 3),
    ("3-5 years of experience", 3),
    ("2+ years experience", 2),
    ("At least 5 years experience", 5),
    ("Experience: 4 years", 4),
    ("Freshers welcome", 0),
    ("Entry-level role, no prior experience needed", 0),
    ("We provide therapy to clients aged 18 years and older", None),  # age, not experience
    ("Requires 500 hours of supervised practice", None),
    ("Great counselling opportunity", None),
])
def test_min_required_experience(text, expected):
    assert min_required_experience(text) == expected


def test_high_experience_role_is_dropped():
    search = make_search()
    search.max_experience_years = 2
    job = Job(source="s", title="Counsellor", company="c", url="u", location="Bengaluru",
              description="We need a counsellor with minimum 5 years of experience.")
    score_job(job, search)
    assert job.experience_years == 5
    assert not keep(job, search)


def test_two_years_or_fresher_is_kept():
    search = make_search()
    search.max_experience_years = 2
    for desc in ["2+ years of experience preferred", "Freshers welcome to apply", "Rewarding counselling role"]:
        job = Job(source="s", title="Counsellor", company="c", url="u", location="Bengaluru", description=desc)
        score_job(job, search)
        assert keep(job, search), desc


def test_rationale_is_generated():
    search = make_search()
    job = Job(source="t", title="EAP Counsellor", company="c", url="u", location="Bengaluru, India")
    score_job(job, search)
    assert job.rationale
    assert "counselling-psychology" in job.rationale
    assert job.match_level in ("High", "Medium", "Low")


def test_sexual_health_cluster_detected_in_description():
    search = make_search()
    job = Job(
        source="t",
        title="Therapist",
        company="Allo",
        url="http://x",
        location="Remote",
        description="Support clients with sexual health concerns and relationships.",
    )
    score_job(job, search)
    assert "sexual_health" in job.matched_clusters


def test_unrelated_job_is_dropped():
    search = make_search()
    job = Job(
        source="t",
        title="Senior Software Engineer",
        company="TechCo",
        url="http://x",
        location="Bangalore",
        description="Build backend services in Go.",
    )
    score_job(job, search)
    assert not keep(job, search)


def test_remote_kept_when_remote_ok():
    search = make_search()
    job = Job(source="t", title="Counsellor", company="c", url="u", location="Anywhere", remote=True)
    assert location_match(job, search)


def test_location_excludes_other_city_when_not_remote():
    search = make_search()
    job = Job(source="t", title="Counsellor", company="c", url="u", location="Berlin, Germany")
    assert not location_match(job, search)


def test_us_remote_role_is_filtered_out():
    search = make_search()
    for loc in ("Remote, United States", "Remote - Illinois", "Remote US Nationwide"):
        job = Job(source="t", title="Counsellor", company="c", url="u", location=loc, remote=True)
        assert not location_match(job, search), loc


def test_india_remote_and_generic_remote_are_kept():
    search = make_search()
    assert location_match(Job(source="t", title="C", company="c", url="u", location="Remote, India", remote=True), search)
    assert location_match(Job(source="t", title="C", company="c", url="u", location="Remote", remote=True), search)


def test_config_remote_exclude_marker_extends_builtin():
    search = make_search()
    search.remote_exclude_markers = ["singapore"]
    job = Job(source="t", title="Counsellor", company="c", url="u", location="Remote - Singapore", remote=True)
    assert not location_match(job, search)


def test_excluded_title_is_dropped_even_if_it_matches():
    search = make_search()
    job = Job(
        source="t",
        title="Admission Counsellor",
        company="EdTech Co",
        url="u",
        location="Bangalore",
    )
    score_job(job, search)
    # It matches the clinical cluster and location, but the exclude list wins.
    assert job.excluded
    assert not keep(job, search)


def test_scoring_handles_none_and_bad_fields():
    search = make_search()
    # Sources occasionally hand us None/odd fields — must not crash.
    job = Job(source="s", title=None, company=None, url="u", location=None,
              description=None, tags=[None, "x"])
    score_job(job, search)  # should not raise
    assert job.score >= 0
    assert keep(job, search) is False  # nothing matched


def test_company_blocklist_excludes():
    search = make_search()
    search.exclude_companies = ["EdTechMill", "Byju"]
    job = Job(source="t", title="Counsellor", company="Byju's Learning", url="u", location="Bengaluru")
    score_job(job, search)
    assert job.excluded
    assert not keep(job, search)


def test_legit_counsellor_not_excluded():
    search = make_search()
    job = Job(source="t", title="Wellbeing Counsellor", company="School", url="u", location="Bangalore")
    score_job(job, search)
    assert not job.excluded
    assert keep(job, search)


def test_indiana_does_not_match_india_location():
    search = make_search()
    job = Job(source="t", title="Counsellor", company="c", url="u", location="Dale, Indiana")
    assert not location_match(job, search)


def test_word_boundary_avoids_false_positive():
    search = make_search()
    # "eap" appears inside "cheaper" but should not match "EAP counsellor" token.
    job = Job(source="t", title="Cheaper widgets seller", company="c", url="u", location="India")
    score_job(job, search)
    assert "corporate_wellness" not in job.matched_clusters
