"""Arbeitnow public job board API (keyless)."""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://www.arbeitnow.com/api/job-board-api"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    jobs: list[Job] = []
    max_pages = int(source_config.get("max_pages", 3))
    for page in range(1, max_pages + 1):
        resp = http_get(API, params={"page": page})
        if resp is None:
            break
        try:
            payload = resp.json()
        except ValueError:
            break
        data = payload.get("data", [])
        if not data:
            break
        for item in data:
            jobs.append(
                Job(
                    source="arbeitnow",
                    title=item.get("title", ""),
                    company=item.get("company_name", ""),
                    url=item.get("url", ""),
                    location=item.get("location", ""),
                    description=strip_html(item.get("description", "")),
                    posted_at=parse_date(item.get("created_at")),
                    remote=bool(item.get("remote")),
                    tags=item.get("tags", []) or [],
                )
            )
    return jobs
