"""Remotive public JSON API (keyless). Global remote roles."""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://remotive.com/api/remote-jobs"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    jobs: list[Job] = []
    seen_urls: set[str] = set()
    # Query per keyword to widen coverage; the API supports a `search` param.
    queries = source_config.get("queries") or search.all_keywords
    for q in queries:
        resp = http_get(API, params={"search": q, "limit": 50})
        if resp is None:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        for item in payload.get("jobs", []):
            url = item.get("url", "")
            if url in seen_urls:
                continue
            seen_urls.add(url)
            jobs.append(
                Job(
                    source="remotive",
                    title=item.get("title", ""),
                    company=item.get("company_name", ""),
                    url=url,
                    location=item.get("candidate_required_location", "") or "Remote",
                    description=strip_html(item.get("description", "")),
                    posted_at=parse_date(item.get("publication_date")),
                    salary=item.get("salary", "") or "",
                    remote=True,
                    tags=item.get("tags", []) or [],
                )
            )
    return jobs
