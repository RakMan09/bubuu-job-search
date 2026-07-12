"""Relevance scoring and location filtering for job postings."""

from __future__ import annotations

import re

from .config import SearchConfig
from .models import Job

TITLE_MATCH = 12
TITLE_PARTIAL = 4
DESC_MATCH = 2
REMOTE_BONUS = 6
LOCATION_BONUS = 8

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


def _tokenize(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower())


def _keyword_in(keyword: str, haystack: str) -> bool:
    kw = keyword.lower().strip()
    if not kw:
        return False
    # Word-boundary-ish match so "eap" doesn't match "cheap".
    return re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", haystack) is not None


def location_match(job: Job, search: SearchConfig) -> bool:
    loc = _tokenize(job.location)

    # An explicit wanted location always wins (e.g. "Remote, India").
    for wanted in search.locations:
        if _keyword_in(wanted, loc):
            return True

    is_remote = bool(job.remote) or any(
        tok in loc for tok in ("remote", "anywhere", "work from home", "worldwide", "global")
    )
    if is_remote and search.remote_ok:
        markers = FOREIGN_REMOTE | {m.lower() for m in search.remote_exclude_markers}
        if any(_keyword_in(m, loc) for m in markers):
            return False  # remote but locked to a foreign market
        return True

    if not loc:
        # Unknown location: don't hard-exclude, let scoring decide.
        return search.remote_ok
    return False


def score_job(job: Job, search: SearchConfig) -> Job:
    """Score a job in-place against the configured keyword clusters."""
    title = _tokenize(job.title)
    desc = _tokenize(job.description)
    combined_tags = _tokenize(" ".join(job.tags))

    score = 0
    matched_keywords: list[str] = []
    matched_clusters: list[str] = []

    for cluster, keywords in search.keyword_clusters.items():
        cluster_hit = False
        for kw in keywords:
            in_title = _keyword_in(kw, title)
            in_desc = _keyword_in(kw, desc) or _keyword_in(kw, combined_tags)
            if in_title:
                score += TITLE_MATCH
                matched_keywords.append(kw)
                cluster_hit = True
            elif in_desc:
                score += DESC_MATCH
                matched_keywords.append(kw)
                cluster_hit = True
            else:
                # Partial token overlap for multi-word titles.
                parts = [p for p in kw.split() if len(p) > 3]
                if parts and all(_keyword_in(p, title) for p in parts):
                    score += TITLE_PARTIAL
                    cluster_hit = True
        if cluster_hit:
            matched_clusters.append(cluster)

    for hint in NEGATIVE_HINTS:
        if hint in title:
            score -= 20

    # Hard exclusions from config (e.g. edtech "admission counsellor" sales roles).
    job.excluded = any(_keyword_in(kw, title) for kw in search.exclude_keywords)

    loc_ok = location_match(job, search)
    if loc_ok:
        if job.remote:
            score += REMOTE_BONUS
        else:
            score += LOCATION_BONUS

    job.score = max(score, 0)
    # Preserve order, drop duplicates.
    job.matched_keywords = list(dict.fromkeys(matched_keywords))
    job.matched_clusters = list(dict.fromkeys(matched_clusters))
    job.location_ok = loc_ok
    return job


def keep(job: Job, search: SearchConfig) -> bool:
    """Whether a scored job should be kept in results."""
    if job.excluded:
        return False
    if not job.matched_clusters:
        return False
    if not job.location_ok:
        return False
    return job.score >= search.min_score
