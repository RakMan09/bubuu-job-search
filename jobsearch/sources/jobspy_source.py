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
import re
from collections import Counter

from ..config import SearchConfig
from ..models import Job
from .base import posting_fields, strip_html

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
    site_limits = source_config.get("site_results_wanted", {})
    hours_old = source_config.get("hours_old")
    country_indeed = source_config.get("country_indeed", "india")
    fetch_desc = bool(source_config.get("linkedin_fetch_description", True))
    queries = source_config.get("queries") or _default_queries(search)

    remote_location = source_config.get("remote_location", "India")
    remote_queries = source_config.get("remote_queries", [])
    combos = [(remote_location, term, True) for term in remote_queries]
    combos.extend((loc, term, False) for loc in locations for term in queries)
    linkedin_remote = source_config.get("linkedin_remote_filter", False)
    total = len(combos)
    log.info("jobspy: %d queries across %d cities x %d sites (this is the slow part)...",
             total, len(locations), len(sites))

    max_errors = source_config.get("max_consecutive_errors", 0)
    summary_only = set(source_config.get("summary_only_sites", []))
    stop_on_limit = set(source_config.get("stop_on_rate_limit_sites", []))
    allowed_terms = {site: set(terms) for site, terms in source_config.get("site_queries", {}).items()}
    errors: Counter[str] = Counter()
    paused: set[str] = set()
    jobs: list[Job] = []
    seen: set[str] = set()

    def record_status(site: str, error: str, warnings: list[str]) -> None:
        errors[site] = errors[site] + 1 if error else 0
        if error:
            log.warning("%s search failed: %s", site, error)
        restricted = any(
            re.search(r"\b(?:403|406|429)\b|rate[ -]?limit|too many requests", notice, re.I)
            for notice in [error, *warnings] if notice
        )
        if site in stop_on_limit and restricted:
            paused.add(site)
            log.warning("%s limited access. Pausing this board until the next scheduled scan.", site)
        elif max_errors and errors[site] >= max_errors:
            paused.add(site)
            log.warning("Skipping %s for the rest of this scan after repeated errors.", site)

    for i, (location, term, remote_query) in enumerate(combos, 1):
        if not set(sites) - paused:
            log.warning("No JobSpy boards remain available for this scan.")
            break
        active_sites = [
            site for site in sites if site not in paused and (site not in allowed_terms or term in allowed_terms[site])
        ]
        if not active_sites:
            continue
        pct = int(i * 100 / total)
        log.info("jobspy %d/%d (%d%%): searching %r in %s ...", i, total, pct, term, location)
        groups: dict[tuple[bool, int, bool], list[str]] = {}
        # Keep each board's result budget and filters separate while batching
        # boards that can share the same JobSpy call.
        for site in sorted(active_sites, key=lambda name: (name in summary_only, name != "linkedin")):
            options = (
                fetch_desc and site not in summary_only,
                int(site_limits.get(site, results_wanted)),
                bool(linkedin_remote and remote_query and site == "linkedin"),
            )
            groups.setdefault(options, []).append(site)
        added = 0
        for (fetch_details, limit, remote_only), boards in groups.items():
            try:
                df = scrape_jobs(
                    site_name=boards,
                    search_term=term,
                    location=location,
                    google_search_term=f"{term} jobs in {location}" + ("" if location == "India" else ", India"),
                    results_wanted=limit,
                    is_remote=remote_only,
                    hours_old=hours_old,
                    country_indeed=country_indeed,
                    fetch_description=fetch_details,
                )
            except Exception as exc:  # JobSpy raises several network and parse errors.
                if len(boards) == 1:
                    record_status(boards[0], str(exc), [])
                else:
                    log.warning("JobSpy search across %s failed: %s", ", ".join(boards), exc)
                continue
            attributes = getattr(df, "attrs", {})
            for site in boards:
                error = (attributes.get("errors") or {}).get(site) or ""
                warnings = (attributes.get("warnings") or {}).get(site) or []
                record_status(site, error, warnings)
            if df is None:
                continue
            for _, row in df.iterrows():
                job = _row_to_job(row)
                if not job or not job.url or job.url in seen:
                    continue
                job.summary_only = job.source.removeprefix("jobspy:") in summary_only
                seen.add(job.url)
                jobs.append(job)
                added += 1
        log.info("  jobspy %d/%d: +%d postings (%d total so far)", i, total, added, len(jobs))
    totals = Counter(job.source.removeprefix("jobspy:") for job in jobs)
    log.info("jobspy: %d unique raw postings (%s).", len(jobs),
             ", ".join(f"{site}: {totals[site]}" for site in sites))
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
        **posting_fields(_get(row, "date_posted", None), estimated=site in {"glassdoor", "google"}),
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
