"""Workable public widget API (keyless, per-company).

Account = the slug in https://apply.workable.com/<account>. Many startups
(including some India-based wellness/health companies) host careers on Workable.
Configure under sources.workable.accounts.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, posting_fields, strip_html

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
            locations = item.get("locations") or [item.get("location") or item]
            labels = []
            for loc in locations:
                parts = (loc.get("city"), loc.get("region") or loc.get("state"), loc.get("country"))
                label = ", ".join(dict.fromkeys(p for p in parts if isinstance(p, str) and p))
                if label and label not in labels:
                    labels.append(label)
            location = " / ".join(labels)
            remote = bool(item.get("telecommuting") or any(loc.get("telecommuting") for loc in locations))
            experience = item.get("experience")
            mode = item.get("workplace_type") or ("Remote" if remote else "")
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
                    **posting_fields(item.get("published_on") or item.get("created_at"), estimated=not item.get("published_on")),
                    remote=remote,
                    employment_type=item.get("employment_type") or "",
                    reported_experience=experience if isinstance(experience, str) else "",
                    structured_fields={"work_mode": str(mode)} if mode else {},
                    tags=[item.get("department", "")],
                )
            )
    return jobs
