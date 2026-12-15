"""SmartRecruiters public postings API, using each employer's board identifier."""

from __future__ import annotations

from urllib.parse import urlsplit

from ..config import SearchConfig
from ..models import Job
from .base import http_get, posting_fields, strip_html

API = "https://api.smartrecruiters.com/v1/companies/{company}/postings"
BOARD = "https://jobs.smartrecruiters.com"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    companies = source_config.get("companies", [])
    limit = min(100, max(1, int(source_config.get("limit", 100))))
    country = source_config.get("country")
    jobs: list[Job] = []
    for company in companies:
        params = {"limit": limit, "destination": "PUBLIC"}
        if country:
            params["country"] = country
        response = http_get(API.format(company=company), params=params)
        if response is None:
            continue
        try:
            payload = response.json()
        except ValueError:
            continue
        for item in payload.get("content", []) or []:
            loc = item.get("location") or {}
            location = loc.get("fullLocation") or ", ".join(
                part for part in (loc.get("city"), loc.get("region"), loc.get("country")) if part
            )
            posting_id = item.get("id")
            if not posting_id or not item.get("name"):
                continue
            job = Job(
                source=f"smartrecruiters:{company}",
                title=item["name"],
                company=(item.get("company") or {}).get("name", company),
                url=f"{BOARD}/{company}/{posting_id}",
                location=location,
                description=_summary(item),
                **posting_fields(item.get("releasedDate") or item.get("createdOn"),
                                 estimated=not item.get("releasedDate")),
                remote=loc.get("remote") is True,
                employment_type=(item.get("typeOfEmployment") or {}).get("label") or "",
            )
            if loc.get("hybrid") is True:
                job.structured_fields["work_mode"] = "Hybrid"
            jobs.append(job)
    return jobs


def details(job: Job) -> dict:
    company = job.source.split(":", 1)[1]
    posting_id = urlsplit(job.url).path.rsplit("/", 1)[-1]
    response = http_get(f"{API.format(company=company)}/{posting_id}")
    if response is None:
        return {}
    try:
        item = response.json()
    except ValueError:
        return {}
    if str(item.get("id")) != posting_id:
        return {}
    description = _summary(item)
    if item.get("active") is not False and not description:
        return {}
    return {"active": item.get("active") is not False, "description": description}


def _summary(item: dict) -> str:
    sections = ((item.get("jobAd") or {}).get("sections") or {})
    return "\n".join(
        strip_html((sections.get(key) or {}).get("text", ""))
        for key in ("jobDescription", "qualifications", "additionalInformation")
    ).strip()
