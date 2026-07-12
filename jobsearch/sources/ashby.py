"""Ashby job-board API (keyless, per-company).

Org name = the slug in https://jobs.ashbyhq.com/<org>. Configure under
sources.ashby.orgs.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://api.ashbyhq.com/posting-api/job-board/{org}"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    orgs = source_config.get("orgs", [])
    jobs: list[Job] = []
    for org in orgs:
        resp = http_get(API.format(org=org), params={"includeCompensation": "true"})
        if resp is None:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        for item in payload.get("jobs", []):
            loc = item.get("location", "") or ""
            jobs.append(
                Job(
                    source=f"ashby:{org}",
                    title=item.get("title", ""),
                    company=org,
                    url=item.get("jobUrl", ""),
                    location=loc,
                    description=strip_html(item.get("descriptionPlain") or item.get("descriptionHtml", "")),
                    remote=bool(item.get("isRemote")),
                    tags=[item.get("department", ""), item.get("team", "")],
                )
            )
    return jobs
