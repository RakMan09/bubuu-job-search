"""JSearch (RapidAPI) — aggregates Google for Jobs.

This is the single most comprehensive source: Google for Jobs pulls from
LinkedIn, Indeed, Glassdoor, ZipRecruiter, and hundreds of company boards, and
JSearch exposes it as a clean JSON API with an India country filter.

Free tier available. Get a key at https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch
and set RAPIDAPI_KEY (or put it in config). Skipped gracefully without a key.
"""

from __future__ import annotations

import logging

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

log = logging.getLogger("jobsearch.sources.jsearch")

API = "https://jsearch.p.rapidapi.com/search"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    api_key = source_config.get("api_key")
    if not api_key:
        log.info("JSearch skipped: api_key (RAPIDAPI_KEY) not configured.")
        return []

    host = source_config.get("host", "jsearch.p.rapidapi.com")
    country = source_config.get("country", "in")
    num_pages = int(source_config.get("num_pages", 1))
    locations = source_config.get("locations") or [source_config.get("location", "Bangalore, India")]
    queries = source_config.get("queries") or _default_queries(search)
    headers = {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": host}

    jobs: list[Job] = []
    seen: set[str] = set()
    for location in locations:
        for q in queries:
            resp = http_get(
                API,
                params={
                    "query": f"{q} in {location}",
                    "page": 1,
                    "num_pages": num_pages,
                    "country": country,
                },
                headers=headers,
            )
            if resp is None:
                # A failure on the very first call is almost always an auth /
                # subscription problem — stop instead of spamming for every query.
                if not jobs and location == locations[0] and q == queries[0]:
                    log.warning(
                        "JSearch request failed. Make sure you've SUBSCRIBED to "
                        "JSearch on RapidAPI (free 'Basic' plan) — a key alone "
                        "isn't enough — and that RAPIDAPI_KEY is the key shown on "
                        "the JSearch endpoints page. Skipping JSearch."
                    )
                    return []
                continue
            try:
                payload = resp.json()
            except ValueError:
                continue
            for item in payload.get("data", []) or []:
                url = item.get("job_apply_link") or item.get("job_google_link") or ""
                if url in seen:
                    continue
                seen.add(url)
                jobs.append(
                    Job(
                        source="jsearch",
                        title=item.get("job_title", ""),
                        company=item.get("employer_name", "") or "",
                        url=url,
                        location=_location(item),
                        description=strip_html(item.get("job_description", "")),
                        posted_at=parse_date(item.get("job_posted_at_datetime_utc")),
                        salary=_salary(item),
                        remote=bool(item.get("job_is_remote")),
                        tags=[item.get("job_employment_type", "") or ""],
                    )
                )
    return jobs


def _default_queries(search: SearchConfig) -> list[str]:
    return [kws[0] for kws in search.keyword_clusters.values() if kws]


def _location(item: dict) -> str:
    parts = [item.get("job_city"), item.get("job_state"), item.get("job_country")]
    return ", ".join(p for p in parts if p)


def _salary(item: dict) -> str:
    lo, hi = item.get("job_min_salary"), item.get("job_max_salary")
    cur = item.get("job_salary_currency", "") or ""
    if lo and hi:
        return f"{cur} {int(lo):,} - {int(hi):,} {item.get('job_salary_period') or ''}".strip()
    return ""
