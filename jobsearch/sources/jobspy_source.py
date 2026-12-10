"""Optional aggregator via python-jobspy.

Covers the big portals the free APIs can't reach: LinkedIn, Indeed, Glassdoor,
Google Jobs, Naukri, ZipRecruiter, Bayt. These portals do not offer open APIs
and prohibit scraping in their terms of service; enabling this source relies on
python-jobspy and is the user's responsibility. It is disabled unless
python-jobspy is installed AND the source is enabled in config.

Install: pip install python-jobspy
"""

from __future__ import annotations

import logging
import os
from collections import Counter

from ..config import SearchConfig
from ..models import Job
from .base import parse_date, strip_html

log = logging.getLogger("jobsearch.sources.jobspy")


def _import_jobspy():
    try:
        from jobspy import scrape_jobs  # type: ignore

        return scrape_jobs
    except ImportError:
        log.info("jobspy skipped: 'python-jobspy' is not installed.")
        return None


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    # In CI / cloud, scraping LinkedIn/Indeed is blocked or wasteful; allow an
    # env switch to skip JobSpy entirely without editing config.
    if os.environ.get("JOBSEARCH_NO_JOBSPY"):
        log.info("jobspy skipped: JOBSEARCH_NO_JOBSPY is set.")
        return []
    scrape_jobs = _import_jobspy()
    if scrape_jobs is None:
        return []

    sites = source_config.get("sites", ["indeed", "linkedin", "google", "naukri"])
    locations = source_config.get("locations") or [source_config.get("location", "Bangalore, India")]
    results_wanted = int(source_config.get("results_wanted", 30))
    hours_old = source_config.get("hours_old")
    country_indeed = source_config.get("country_indeed", "india")
    fetch_desc = bool(source_config.get("linkedin_fetch_description", True))
    queries = source_config.get("queries") or _default_queries(search)

    combos = [(loc, term) for loc in locations for term in queries]
    remote_queries = source_config.get("remote_queries", [])
    combos = [(source_config.get("remote_location", "India"), term) for term in remote_queries] + combos
    total = len(combos)
    log.info("jobspy: %d queries across %d cities x %d sites (this is the slow part)...",
             total, len(locations), len(sites))

    max_errors = source_config.get("max_consecutive_errors", 0)
    errors: Counter[str] = Counter()
    jobs: list[Job] = []
    seen: set[str] = set()
    for i, (location, term) in enumerate(combos, 1):
        active_sites = [site for site in sites if not max_errors or errors[site] < max_errors]
        if not active_sites:
            log.warning("No JobSpy boards remain available for this scan.")
            break
        pct = int(i * 100 / total) if total else 100
        log.info("jobspy %d/%d (%d%%): searching %r in %s ...", i, total, pct, term, location)
        try:
            df = scrape_jobs(
                site_name=active_sites,
                search_term=term,
                location=location,
                google_search_term=f"{term} jobs in {location}" + ("" if location == "India" else ", India"),
                results_wanted=results_wanted,
                hours_old=hours_old,
                country_indeed=country_indeed,
                fetch_description=fetch_desc,
            )
        except Exception as exc:  # jobspy raises a variety of network/parse errors
            log.warning("  jobspy %d/%d failed (%r @ %r): %s", i, total, term, location, exc)
            continue
        for site in active_sites:
            error = (getattr(df, "attrs", {}).get("errors") or {}).get(site)
            if error:
                errors[site] += 1
                log.warning("%s search failed: %s", site, error)
                if max_errors and errors[site] == max_errors:
                    log.warning("Skipping %s for the rest of this scan.", site)
            else:
                errors[site] = 0
        if df is None or len(df) == 0:
            continue
        added = 0
        for _, row in df.iterrows():
            job = _row_to_job(row)
            if not job or not job.url or job.url in seen:
                continue
            seen.add(job.url)
            jobs.append(job)
            added += 1
        log.info("  jobspy %d/%d: +%d postings (%d total so far)", i, total, added, len(jobs))
    log.info("jobspy: done — %d postings collected.", len(jobs))
    return jobs


def _default_queries(search: SearchConfig) -> list[str]:
    return [kws[0] for kws in search.keyword_clusters.values() if kws]


def _get(row, key, default=""):
    try:
        val = row.get(key, default)
    except AttributeError:
        val = default
    if val is None:
        return default
    # Normalize pandas NaN.
    try:
        import math

        if isinstance(val, float) and math.isnan(val):
            return default
    except Exception:
        pass
    return val


def _row_to_job(row) -> Job | None:
    title = str(_get(row, "title"))
    if not title:
        return None
    site = str(_get(row, "site", "jobspy"))
    is_remote = _get(row, "is_remote", None)
    return Job(
        source=f"jobspy:{site}",
        title=title,
        company=str(_get(row, "company")),
        url=str(_get(row, "job_url")),
        location=str(_get(row, "location")),
        description=strip_html(str(_get(row, "description"))),
        posted_at=parse_date(_get(row, "date_posted", None)),
        salary=_salary(row),
        reported_experience=str(_get(row, "experience_range")),
        remote=bool(is_remote) if is_remote in (True, False) else None,
    )


def _salary(row) -> str:
    if _get(row, "salary_source") == "estimated":
        return ""
    lo = _get(row, "min_amount", None)
    hi = _get(row, "max_amount", None)
    currency = _get(row, "currency", "")
    interval = _get(row, "interval", "")
    if currency == "INR" and 0 < (hi or lo or 0) < 100 and str(interval) in {"yearly", "monthly"}:
        return ""  # Some feeds return small INR figures with an unspecified multiplier.
    if lo and hi and lo != hi:
        return f"{currency} {lo:,.2f} - {hi:,.2f} {interval}".strip()
    if lo:
        prefix = "From " if hi is None else ""
        return f"{prefix}{currency} {lo:,.2f} {interval}".strip()
    if hi:
        return f"Up to {currency} {hi:,.2f} {interval}".strip()
    return ""
