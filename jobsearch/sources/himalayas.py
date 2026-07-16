"""Himalayas remote-jobs API (keyless). Global remote roles."""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://himalayas.app/jobs/api"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    limit = int(source_config.get("limit", 100))
    resp = http_get(API, params={"limit": limit})
    if resp is None:
        return []
    try:
        payload = resp.json()
    except ValueError:
        return []

    jobs: list[Job] = []
    for item in payload.get("jobs", []) or []:
        locs = item.get("locationRestrictions") or []
        location = ", ".join(locs) if locs else "Remote"
        jobs.append(
            Job(
                source="himalayas",
                title=item.get("title", ""),
                company=item.get("companyName", ""),
                url=item.get("applicationLink") or item.get("guid", ""),
                location=location,
                description=strip_html(item.get("description") or item.get("excerpt", "")),
                posted_at=parse_date(item.get("pubDate")),
                remote=True,
                tags=item.get("categories", []) or [],
            )
        )
    return jobs
