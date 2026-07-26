"""Relevance scoring and location filtering for job postings."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .config import SearchConfig
from .models import Job

# Scores are normalized to a 0-100 scale. The component caps below are chosen
# so that a strong, well-located, on-target role lands around 80-100 while a
# single-keyword remote role lands in the 30s.
TITLE_KEYWORD_PTS = 22      # each target keyword found in the title
TITLE_PARTIAL_PTS = 8       # all significant words of a keyword present in title
TITLE_CAP = 55              # max contribution from title keyword hits
BREADTH_PTS = 10            # per extra keyword-cluster matched (breadth of fit)
BREADTH_CAP = 20
DESC_KEYWORD_PTS = 4        # each target keyword found only in the description
DESC_CAP = 12
LOCATION_WANTED_PTS = 30    # location matches a wanted city/region
LOCATION_REMOTE_PTS = 18    # generic remote (allowed) but no explicit match
NEGATIVE_PTS = 40           # per "negative hint" in the title
RECENT_72H_PTS = 12         # posted within the last 3 days
RECENT_7D_PTS = 5           # posted within the last week
SCORE_MAX = 100

# Strong technical markers that essentially never appear in genuine
# counselling / wellness / people roles. If two or more show up (title or
# description) the posting is treated as a technical role and dropped, even if
# its title coincidentally matched a keyword (e.g. "Wellness Data Engineer").
TECH_TERMS = (
    "sql", "python", "java", "javascript", "typescript", "kubernetes", "docker",
    "terraform", "machine learning", "deep learning", "tensorflow", "pytorch",
    "data pipeline", "etl", "spark", "hadoop", "microservices", "rest api",
    "react", "node.js", "c++", "golang", "devops", "ci/cd", "aws", "azure",
    "gcp", "data warehouse", "tableau", "power bi", "selenium", "scala",
    "kafka", "snowflake", "data analytics", "data science",
)

# Words that strongly suggest an unrelated (e.g. engineering) posting even
# when a stray keyword coincidentally matches.
NEGATIVE_HINTS = (
    "software engineer",
    "devops",
    "data scientist",
    "backend developer",
    "frontend developer",
    "full stack",
    "sales executive",
    "account executive",
)

# A "remote" role restricted to one of these markets is not actionable from
# India, so it is filtered out even when remote roles are allowed. Extend via
# search.remote_exclude_markers in config.
FOREIGN_REMOTE = {
    "united states", "usa", "u.s", "us nationwide", "nationwide", "canada",
    "united kingdom", "great britain", "europe", "germany", "france",
    "netherlands", "spain", "ireland", "portugal", "poland", "brazil",
    "mexico", "costa rica", "argentina", "colombia",
    # US states (Indeed/Greenhouse frequently label remote roles by state).
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "hampshire", "jersey",
    "mexico", "york", "carolina", "dakota", "ohio", "oklahoma", "oregon",
    "pennsylvania", "rhode island", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "wisconsin", "wyoming",
}


# Tokens that mean "country only" — a location string that reduces to just
# these (e.g. "India") carries no city/state info, unlike a known other city
# ("Meerut, Uttar Pradesh, India"). Common for affiliate/network-style roles
# (e.g. Lyra Health's "Affiliate EAP Counsellor") that aren't location-locked.
_COUNTRY_ONLY_TOKENS = {"india", "in"}


def _is_country_only_location(loc: str) -> bool:
    tokens = set(loc.split())
    return bool(tokens) and tokens <= _COUNTRY_ONLY_TOKENS


def _tokenize(text) -> str:
    # Treat "&" as "and" so "L&D" -> "l and d" and "Learning & Development"
    # matches "learning and development". Collapse whitespace for stable matching.
    # None-safe: sources occasionally hand us None/non-str fields.
    if not text:
        return ""
    t = str(text).lower().replace("&", " and ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---- Experience-requirement parsing -------------------------------------
# We only trust a number as "years of experience" when it appears near an
# experience keyword (or an explicit "minimum N years"), so ages like
# "clients aged 18 years" or "500 hours" don't get misread.
_FRESHER = re.compile(
    r"\b(fresher|freshers|fresh graduate|entry[ -]?level|no (?:prior )?experience|"
    r"0\s*[-–]\s*\d\s*years?)\b"
)
_MIN_PAT = re.compile(r"(?:minimum|min\.?|at\s*least)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b")
_EXP_BEFORE = re.compile(r"(?:experience|exp)\D{0,40}?(\d{1,2})\s*(?:\+|to|–|—|-)?\s*(\d{0,2})\s*(?:years?|yrs?)\b")
_EXP_AFTER = re.compile(r"(\d{1,2})\s*(?:\+|to|–|—|-)?\s*(\d{0,2})\s*(?:years?|yrs?)\D{0,25}?(?:experience|exp)\b")


def min_required_experience(text: str) -> int | None:
    """Best-effort minimum years of experience a posting requires.

    Returns the lowest qualifying threshold found (so a "3-5 years" range gives
    3, "2+ years" gives 2), or None when no experience requirement is stated.
    """
    if not text:
        return None
    t = text.lower()
    candidates: list[int] = []
    if _FRESHER.search(t):
        candidates.append(0)
    for m in _MIN_PAT.finditer(t):
        candidates.append(int(m.group(1)))
    for pat in (_EXP_BEFORE, _EXP_AFTER):
        for m in pat.finditer(t):
            val = int(m.group(1))
            if val <= 40:  # ignore implausible values (likely ages/typos)
                candidates.append(val)
    return min(candidates) if candidates else None


def _keyword_in(keyword: str, haystack: str) -> bool:
    # Normalize the keyword the same way as the haystack so "&", punctuation and
    # spacing match consistently (haystack is already tokenized by callers).
    kw = _tokenize(keyword)
    if not kw:
        return False
    # Word-boundary-ish match so "eap" doesn't match "cheap".
    return re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", haystack) is not None


def region_of(job: Job, search: SearchConfig) -> str:
    """Group a job into a configured region (e.g. Bangalore / Delhi / Delhi NCR).

    Regions are checked in config order, so list the more specific group (e.g.
    "Delhi NCR" with Noida/Gurugram) before the broader "Delhi" one.
    """
    loc = _tokenize(job.location)
    for region, terms in search.regions.items():
        if any(_keyword_in(t, loc) for t in terms):
            return region
    if job.remote or "remote" in loc or "anywhere" in loc:
        return "Remote"
    if location_kind(job, search) == "wanted" and _is_country_only_location(loc):
        # No city/state given at all — could well be a target city; don't lump
        # it in with known-other-city postings that "regions_only" filters out.
        return "India (unspecified)"
    return "Other"


def location_kind(job: Job, search: SearchConfig) -> str | None:
    """Return "wanted" for an explicit location match, "remote" for an allowed
    generic remote role, or None if the job should be excluded on location."""
    loc = _tokenize(job.location)

    # An explicit wanted location always wins (e.g. "Remote, India").
    for wanted in search.locations:
        if _keyword_in(wanted, loc):
            return "wanted"

    is_remote = bool(job.remote) or any(
        tok in loc for tok in ("remote", "anywhere", "work from home", "worldwide", "global")
    )
    if is_remote and search.remote_ok:
        markers = FOREIGN_REMOTE | {m.lower() for m in search.remote_exclude_markers}
        if any(_keyword_in(m, loc) for m in markers):
            return None  # remote but locked to a foreign market
        return "remote"

    if not loc:
        # Unknown location: don't hard-exclude, let scoring decide.
        return "remote" if search.remote_ok else None
    return None


def location_match(job: Job, search: SearchConfig) -> bool:
    return location_kind(job, search) is not None


def score_job(job: Job, search: SearchConfig) -> Job:
    """Score a job in-place, producing a normalized 0-100 relevance score."""
    title = _tokenize(job.title)
    desc = _tokenize(job.description)
    combined_tags = _tokenize(" ".join(str(t) for t in (job.tags or []) if t))

    title_hits = 0
    partial_hits = 0
    desc_hits = 0
    matched_keywords: list[str] = []
    matched_clusters: list[str] = []

    for cluster, keywords in search.keyword_clusters.items():
        cluster_hit = False
        for kw in keywords:
            if _keyword_in(kw, title):
                title_hits += 1
                matched_keywords.append(kw)
                cluster_hit = True
            elif _keyword_in(kw, desc) or _keyword_in(kw, combined_tags):
                desc_hits += 1
                matched_keywords.append(kw)
                cluster_hit = True
            else:
                # Partial match only for multi-word keywords: require at least
                # two significant words so a phrase like "L&D associate" can't
                # match any title merely containing the generic word "associate".
                parts = [p for p in kw.split() if len(p) > 3]
                if len(parts) >= 2 and all(_keyword_in(p, title) for p in parts):
                    partial_hits += 1
                    cluster_hit = True
        if cluster_hit:
            matched_clusters.append(cluster)

    matched_clusters = list(dict.fromkeys(matched_clusters))

    title_points = min(TITLE_CAP, title_hits * TITLE_KEYWORD_PTS + partial_hits * TITLE_PARTIAL_PTS)
    breadth_points = min(BREADTH_CAP, max(0, len(matched_clusters) - 1) * BREADTH_PTS)
    desc_points = min(DESC_CAP, desc_hits * DESC_KEYWORD_PTS)

    kind = location_kind(job, search)
    if kind == "wanted":
        location_points = LOCATION_WANTED_PTS
    elif kind == "remote":
        location_points = LOCATION_REMOTE_PTS
    else:
        location_points = 0

    negatives = sum(NEGATIVE_PTS for hint in NEGATIVE_HINTS if hint in title)
    recency = _recency_points(job)

    raw = title_points + breadth_points + desc_points + location_points + recency - negatives
    job.score = max(0, min(SCORE_MAX, round(raw)))

    # Hard exclusions from config (e.g. edtech "admission counsellor" sales roles).
    job.excluded = any(_keyword_in(kw, title) for kw in search.exclude_keywords)
    if not job.excluded and search.exclude_companies:
        company = (job.company or "").lower()
        job.excluded = any(c.lower() in company for c in search.exclude_companies if c)

    # Technical role detection (SQL / analytics / engineering) from title+desc.
    haystack = f"{title} {desc} {combined_tags}"
    tech_hits = {t for t in TECH_TERMS if _keyword_in(t, haystack)}
    job.technical = len(tech_hits) >= 2

    job.matched_keywords = list(dict.fromkeys(matched_keywords))
    job.matched_clusters = matched_clusters
    job.location_ok = kind is not None
    job.title_matched = (title_hits + partial_hits) > 0
    job.match_level = match_level(job.score)
    job.region = region_of(job, search)
    job.experience_years = min_required_experience(f"{job.title} {job.description}")
    job.rationale = build_rationale(job)
    return job


def _age_days(job: Job) -> int | None:
    if job.posted_at is None:
        return None
    posted = job.posted_at
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - posted).days)


def _recency_points(job: Job) -> int:
    age = _age_days(job)
    if age is None:
        return 0
    if age <= 3:
        return RECENT_72H_PTS
    if age <= 7:
        return RECENT_7D_PTS
    return 0


def match_level(score: int) -> str:
    if score >= 65:
        return "High"
    if score >= 45:
        return "Medium"
    return "Low"


_CLUSTER_PHRASE = {
    "clinical": "Clinical / counselling role",
    "corporate_wellness": "Corporate wellness / employee wellbeing role",
    "sexual_health": "Sexual & relationship health role",
    "training_sel": "Training & facilitation / L&D role",
    "people_culture": "People / culture / employee-experience role",
    "programs_policy": "Programme / policy / research role (social sector)",
    "coaching": "Coaching role (behaviour / health / wellbeing)",
    "companion_wellness": "Emotional wellness / companion support role",
    "education_counselling": "Student mentorship / education-counselling role",
    "student_success_support": "Student-facing / customer-support role",
}


def build_rationale(job: Job) -> str:
    """One-sentence explanation of why this role is relevant."""
    primary = job.matched_clusters[0] if job.matched_clusters else None
    lead = _CLUSTER_PHRASE.get(primary, "Relevant role")
    where = ""
    if job.location:
        where = f" in {job.location.split(',')[0].strip()}"
    elif job.remote:
        where = " (remote)"
    age = _age_days(job)
    fresh = ""
    if age is not None:
        fresh = " · posted today" if age <= 0 else f" · posted {age}d ago"
    return f"{lead}{where} — aligns with a counselling-psychology background{fresh}."


def keep(job: Job, search: SearchConfig) -> bool:
    """Whether a scored job should be kept in results."""
    if job.excluded:
        return False
    if job.technical:
        return False
    if not job.matched_clusters:
        return False
    if search.require_title_match and not job.title_matched:
        # Description-only matches (e.g. an engineering role whose JD mentions
        # "employee wellbeing") are dropped when a title match is required.
        return False
    if (
        search.max_experience_years is not None
        and job.experience_years is not None
        and job.experience_years > search.max_experience_years
    ):
        return False
    if not job.location_ok:
        return False
    if search.regions_only and search.regions and job.region == "Other":
        # Only keep configured regions (+ Remote); drop far-flung cities that
        # only matched the broad "India" location (e.g. Meerut, Pune).
        return False
    return job.score >= search.min_score
