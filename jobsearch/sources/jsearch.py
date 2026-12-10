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
DIRECT_API = "https://api.openwebninja.com/jsearch/search-v2"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    direct_key = source_config.get("direct_api_key")
    api_key = source_config.get("api_key")
    if not (direct_key or api_key):
        log.info("JSearch skipped: JSEARCH_API_KEY or RAPIDAPI_KEY is required.")
        return []

    host = source_config.get("host", "jsearch.p.rapidapi.com")
    country = source_config.get("country", "in")
    num_pages = int(source_config.get("num_pages", 1))
    locations = source_config.get("locations") or [source_config.get("location", "Bangalore, India")]
    queries = source_config.get("queries") or _default_queries(search)
    headers = {"X-API-Key": direct_key} if direct_key else {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": host}
    endpoint = DIRECT_API if direct_key else API
    pagination = {"num_pages": num_pages}
    if not direct_key:
        pagination["page"] = 1

    jobs: list[Job] = []
    seen: set[str] = set()
    for location in locations:
        for q in queries:
            resp = http_get(
                endpoint,
                params={
                    "query": f"{q} in {location}",
                    **pagination,
                    "country": country,
                },
                headers=headers,
            )
            if resp is None:
                # A failure on the very first call is almost always an auth /
                # subscription problem — stop instead of spamming for every query.
                if not jobs and location == locations[0] and q == queries[0]:
                    log.warning(
                        "JSearch did not return a response. Check the API credential, subscription "
                        "and quota for the selected provider. Skipping the remaining JSearch queries."
                    )
                    return []
                continue
            try:
                payload = resp.json()
            except ValueError:
                continue
            data = payload.get("data", [])
            if isinstance(data, dict):
                data = data.get("jobs", [])
            for item in data or []:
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
                        employment_type=item.get("job_employment_type", "") or "",
                        tags=[item.get("job_employment_type", "") or ""],
                    )
                )
    return jobs


def _default_queries(search: SearchConfig) -> list[str]:
    return [kws[0] for kws in search.keyword_clusters.values() if kws]


def _location(item: dict) -> str:
    if item.get("job_location"):
        return item["job_location"]
    parts = [item.get("job_city"), item.get("job_state"), item.get("job_country")]
    return ", ".join(p for p in parts if p)


def _salary(item: dict) -> str:
    lo, hi = item.get("job_min_salary"), item.get("job_max_salary")
    cur = item.get("job_salary_currency", "") or ""
    if lo and hi:
        return f"{cur} {int(lo):,} - {int(hi):,} {item.get('job_salary_period') or ''}".strip()
    return ""
