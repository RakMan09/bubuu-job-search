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

# HTTP only — the API does not serve HTTPS (an https:// request is reset,
# which shows up as SSL UNEXPECTED_EOF). It also requires a Referer header.
API = "http://public.api.careerjet.net/search"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    affid = source_config.get("affid")
    if not affid:
        log.info("Careerjet skipped: affid (CAREERJET_AFFID) not configured.")
        return []

    locations = source_config.get("locations") or ["Bangalore", "Delhi", "Noida", "Gurgaon"]
    queries = source_config.get("queries") or _default_queries(search)
    pages = int(source_config.get("pages", 1))
    locale = source_config.get("locale_code", "en_IN")
    referer = source_config.get("referer", "https://example.com")
    headers = {"User-Agent": "Mozilla/5.0", "Referer": referer}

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
                        "locale_code": locale,
                        "pagesize": 50,
                        "page": page,
                        "user_ip": "11.22.33.44",
                        "user_agent": "Mozilla/5.0",
                        "url": referer,
                    },
                    headers=headers,
                )
                if resp is None:
                    # First-call failure is an auth/referer problem — the legacy
                    # API only serves registered affiliates. Stop, don't spam.
                    if not jobs and where == locations[0] and q == queries[0] and page == 1:
                        log.warning(
                            "Careerjet returned an auth error. Its legacy API needs a "
                            "registered affiliate id and matching referer; set "
                            "careerjet.referer to your registered site, or disable it."
                        )
                        return []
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
