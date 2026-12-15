"""Adzuna API (free key required).

Covers India job listings including Bangalore. Register a free app at
https://developer.adzuna.com and set ADZUNA_APP_ID / ADZUNA_APP_KEY (or put
them in config). Without credentials this source is skipped gracefully.
"""

from __future__ import annotations

import logging

from ..config import SearchConfig
from ..models import Job
from .base import http_get, posting_fields, strip_html

log = logging.getLogger("jobsearch.sources.adzuna")

API = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    app_id = source_config.get("app_id")
    app_key = source_config.get("app_key")
    if not app_id or not app_key:
        log.info("Adzuna skipped: app_id/app_key not configured.")
        return []

    country = source_config.get("country", "in")
    wheres = source_config.get("wheres") or [source_config.get("where", "Bangalore")]
    max_pages = int(source_config.get("max_pages", 2))
    results_per_page = int(source_config.get("results_per_page", 50))
    queries = source_config.get("queries") or _default_queries(search)

    jobs: list[Job] = []
    seen: set[str] = set()
    for where in wheres:
        for q in queries:
            for page in range(1, max_pages + 1):
                resp = http_get(
                    API.format(country=country, page=page),
                    params={
                        "app_id": app_id,
                        "app_key": app_key,
                        "what": q,
                        "where": where,
                        "results_per_page": results_per_page,
                        "content-type": "application/json",
                    },
                )
                if resp is None:
                    break
                try:
                    payload = resp.json()
                except ValueError:
                    break
                results = payload.get("results", [])
                if not results:
                    break
                for item in results:
                    url = item.get("redirect_url", "")
                    if url in seen:
                        continue
                    seen.add(url)
                    jobs.append(
                        Job(
                            source="adzuna",
                            title=item.get("title", ""),
                            company=(item.get("company") or {}).get("display_name", ""),
                            url=url,
                            location=(item.get("location") or {}).get("display_name", ""),
                            description=strip_html(item.get("description", "")),
                            **posting_fields(item.get("created"), estimated=True),
                            salary=_salary(item),
                            remote=None,
                        )
                    )
    return jobs


def _default_queries(search: SearchConfig) -> list[str]:
    # One representative query per cluster keeps API usage modest.
    return [kws[0] for kws in search.keyword_clusters.values() if kws]


def _salary(item: dict) -> str:
    if str(item.get("salary_is_predicted", "")).lower() in {"1", "true"}:
        return ""
    lo, hi = item.get("salary_min"), item.get("salary_max")
    if lo and hi:
        return f"INR {int(lo):,} - {int(hi):,} per year"
    return ""
