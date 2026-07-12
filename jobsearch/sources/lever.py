"""Lever postings API (keyless, per-company).

Company token = the slug in https://jobs.lever.co/<token>. Configure under
sources.lever.companies.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://api.lever.co/v0/postings/{company}"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    companies = source_config.get("companies", [])
    jobs: list[Job] = []
    for company in companies:
        resp = http_get(API.format(company=company), params={"mode": "json"})
        if resp is None:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            categories = item.get("categories", {}) or {}
            loc = categories.get("location", "") or ""
            jobs.append(
                Job(
                    source=f"lever:{company}",
                    title=item.get("text", ""),
                    company=company,
                    url=item.get("hostedUrl", ""),
                    location=loc,
                    description=strip_html(item.get("descriptionPlain") or item.get("description", "")),
                    posted_at=parse_date(item.get("createdAt")),
                    remote="remote" in (categories.get("commitment", "") + loc).lower(),
                    tags=[v for v in categories.values() if isinstance(v, str)],
                )
            )
    return jobs
