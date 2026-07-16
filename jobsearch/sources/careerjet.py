"""Careerjet public search API — broad India job aggregator.

Free affiliate id required (instant): https://www.careerjet.com/partners/api/
Set CAREERJET_AFFID (or put affid in config). Skipped gracefully without it.
"""

from __future__ import annotations

import logging

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

log = logging.getLogger("jobsearch.sources.careerjet")

API = "https://public.api.careerjet.net/search"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    affid = source_config.get("affid")
    if not affid:
        log.info("Careerjet skipped: affid (CAREERJET_AFFID) not configured.")
        return []

    locations = source_config.get("locations") or ["Bangalore", "Delhi", "Noida", "Gurgaon"]
    queries = source_config.get("queries") or _default_queries(search)
    pages = int(source_config.get("pages", 1))

    jobs: list[Job] = []
    seen: set[str] = set()
    for where in locations:
        for q in queries:
            for page in range(1, pages + 1):
                resp = http_get(
                    API,
                    params={
                        "affid": affid,
                        "keywords": q,
                        "location": where,
                        "pagesize": 50,
                        "page": page,
                        "contracttype": "",
                        "user_ip": "11.22.33.44",
                        "user_agent": "jobsearch-bot",
                        "url": "https://example.com",
                    },
                )
                if resp is None:
                    break
                try:
                    payload = resp.json()
                except ValueError:
                    break
                results = payload.get("jobs", []) or []
                if not results:
                    break
                for item in results:
                    url = item.get("url", "")
                    if url in seen:
                        continue
                    seen.add(url)
                    jobs.append(
                        Job(
                            source="careerjet",
                            title=item.get("title", ""),
                            company=item.get("company", ""),
                            url=url,
                            location=item.get("locations", ""),
                            description=strip_html(item.get("description", "")),
                            posted_at=parse_date(item.get("date")),
                            salary=item.get("salary", "") or "",
                        )
                    )
    return jobs


def _default_queries(search: SearchConfig) -> list[str]:
    return [kws[0] for kws in search.keyword_clusters.values() if kws]
