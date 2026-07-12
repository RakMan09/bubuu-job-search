"""SmartRecruiters public postings API (keyless, per-company).

Company id = the slug in https://jobs.smartrecruiters.com/<company>. Configure
under sources.smartrecruiters.companies.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://api.smartrecruiters.com/v1/companies/{company}/postings"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    companies = source_config.get("companies", [])
    limit = int(source_config.get("limit", 100))
    jobs: list[Job] = []
    for company in companies:
        resp = http_get(API.format(company=company), params={"limit": limit})
        if resp is None:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        for item in payload.get("content", []) or []:
            loc = item.get("location", {}) or {}
            location = ", ".join(
                p for p in [loc.get("city"), loc.get("region"), loc.get("country")] if p
            )
            jobs.append(
                Job(
                    source=f"smartrecruiters:{company}",
                    title=item.get("name", ""),
                    company=(item.get("company") or {}).get("name", company),
                    url=f"https://jobs.smartrecruiters.com/{company}/{item.get('id', '')}",
                    location=location,
                    description=strip_html(_summary(item)),
                    posted_at=parse_date(item.get("releasedDate") or item.get("createdOn")),
                    remote=bool(loc.get("remote")),
                )
            )
    return jobs


def _summary(item: dict) -> str:
    sections = ((item.get("jobAd") or {}).get("sections") or {})
    parts = []
    for key in ("jobDescription", "qualifications", "companyDescription"):
        text = (sections.get(key) or {}).get("text", "")
        if text:
            parts.append(text)
    return " ".join(parts)
