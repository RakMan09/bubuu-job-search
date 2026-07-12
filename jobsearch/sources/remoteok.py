"""RemoteOK public JSON API (keyless).

Global remote roles. Useful because the profile explicitly offers online
sessions, so remote counselling / wellness roles are in scope.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://remoteok.com/api"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    resp = http_get(API)
    if resp is None:
        return []
    try:
        data = resp.json()
    except ValueError:
        return []

    jobs: list[Job] = []
    for item in data:
        if not isinstance(item, dict) or "position" not in item:
            continue  # first element is legal notice
        jobs.append(
            Job(
                source="remoteok",
                title=item.get("position", ""),
                company=item.get("company", ""),
                url=item.get("url", ""),
                location=item.get("location", "") or "Remote",
                description=strip_html(item.get("description", "")),
                posted_at=parse_date(item.get("date")),
                salary=_salary(item),
                remote=True,
                tags=item.get("tags", []) or [],
            )
        )
    return jobs


def _salary(item: dict) -> str:
    lo, hi = item.get("salary_min"), item.get("salary_max")
    if lo and hi:
        return f"${lo:,} - ${hi:,}"
    return ""
