"""Lever postings API (keyless, per-company).

Company token = the slug in https://jobs.lever.co/<token>. Configure under
sources.lever.companies.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, posting_fields, strip_html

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
            locations = categories.get("allLocations") or [categories.get("location")]
            locations = [part for part in locations if isinstance(part, str) and part]
            if item.get("country") == "IN" and not any("india" in part.lower() for part in locations):
                locations.append("India")
            loc = " / ".join(locations)
            jobs.append(
                Job(
                    source=f"lever:{company}",
                    title=item.get("text", ""),
                    company=company,
                    url=item.get("hostedUrl", ""),
                    location=loc,
                    description=strip_html(item.get("descriptionPlain") or item.get("description", "")),
                    **posting_fields(item.get("createdAt"), estimated=True),
                    remote=item.get("workplaceType") == "remote" or "remote" in loc.lower(),
                    employment_type=categories.get("commitment") or "",
                    structured_fields={"work_mode": item["workplaceType"].title()} if item.get("workplaceType") not in (None, "", "unspecified") else {},
                    tags=[v for v in categories.values() if isinstance(v, str)],
                )
            )
    return jobs
