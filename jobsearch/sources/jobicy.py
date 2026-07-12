"""Jobicy public remote-jobs API (keyless)."""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://jobicy.com/api/v2/remote-jobs"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    resp = http_get(API, params={"count": source_config.get("count", 50)})
    if resp is None:
        return []
    try:
        payload = resp.json()
    except ValueError:
        return []

    jobs: list[Job] = []
    for item in payload.get("jobs", []):
        jobs.append(
            Job(
                source="jobicy",
                title=item.get("jobTitle", ""),
                company=item.get("companyName", ""),
                url=item.get("url", ""),
                location=item.get("jobGeo", "") or "Remote",
                description=strip_html(item.get("jobExcerpt", "")),
                posted_at=parse_date(item.get("pubDate")),
                salary=_salary(item),
                remote=True,
                tags=item.get("jobIndustry", []) or [],
            )
        )
    return jobs


def _salary(item: dict) -> str:
    lo, hi = item.get("annualSalaryMin"), item.get("annualSalaryMax")
    cur = item.get("salaryCurrency", "")
    if lo and hi:
        return f"{cur} {lo:,} - {hi:,}".strip()
    return ""
