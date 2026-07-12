"""Recruitee public offers API (keyless, per-company).

Company = the subdomain in https://<company>.recruitee.com. Configure under
sources.recruitee.companies.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://{company}.recruitee.com/api/offers/"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    companies = source_config.get("companies", [])
    jobs: list[Job] = []
    for company in companies:
        resp = http_get(API.format(company=company))
        if resp is None:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        for item in payload.get("offers", []) or []:
            location = item.get("location") or ", ".join(
                p for p in [item.get("city"), item.get("country")] if p
            )
            jobs.append(
                Job(
                    source=f"recruitee:{company}",
                    title=item.get("title", ""),
                    company=item.get("company_name", company) or company,
                    url=item.get("careers_url") or item.get("careers_apply_url", ""),
                    location=location or "",
                    description=strip_html(item.get("description", "")),
                    posted_at=parse_date(item.get("published_at")),
                    remote="remote" in (location or "").lower(),
                    tags=item.get("tags", []) or [],
                )
            )
    return jobs
