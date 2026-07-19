"""Workable public widget API (keyless, per-company).

Account = the slug in https://apply.workable.com/<account>. Many startups
(including some India-based wellness/health companies) host careers on Workable.
Configure under sources.workable.accounts.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://apply.workable.com/api/v1/widget/accounts/{account}"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    accounts = source_config.get("accounts", [])
    jobs: list[Job] = []
    for account in accounts:
        resp = http_get(API.format(account=account), params={"details": "true"})
        if resp is None:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        for item in payload.get("jobs", []) or []:
            loc = item.get("location", {}) or {}
            location = ", ".join(
                p for p in [loc.get("city"), loc.get("region"), loc.get("country")] if p
            )
            shortcode = item.get("shortcode", "")
            url = item.get("url") or item.get("application_url") or (
                f"https://apply.workable.com/{account}/j/{shortcode}" if shortcode else ""
            )
            jobs.append(
                Job(
                    source=f"workable:{account}",
                    title=item.get("title", ""),
                    company=(payload.get("name") or account),
                    url=url,
                    location=location,
                    description=strip_html(item.get("description", "")),
                    posted_at=parse_date(item.get("published_on") or item.get("created_at")),
                    remote=bool(loc.get("telecommuting")),
                    tags=[item.get("department", "")],
                )
            )
    return jobs
