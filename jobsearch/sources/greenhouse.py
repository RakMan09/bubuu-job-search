"""Greenhouse board API (keyless, per-company).

Many wellness / EAP employers run their careers pages on Greenhouse. Configure
the list of board tokens in config under sources.greenhouse.boards.
Board token = the slug in https://boards.greenhouse.io/<token>.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    boards = source_config.get("boards", [])
    jobs: list[Job] = []
    for board in boards:
        resp = http_get(API.format(board=board), params={"content": "true"})
        if resp is None:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        for item in payload.get("jobs", []):
            loc = (item.get("location") or {}).get("name", "")
            jobs.append(
                Job(
                    source=f"greenhouse:{board}",
                    title=item.get("title", ""),
                    company=board,
                    url=item.get("absolute_url", ""),
                    location=loc,
                    description=strip_html(item.get("content", "")),
                    posted_at=parse_date(item.get("updated_at")),
                    remote="remote" in loc.lower(),
                )
            )
    return jobs
