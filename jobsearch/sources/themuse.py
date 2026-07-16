"""The Muse public jobs API (keyless).

Good for People/HR, L&D, and wellbeing roles at companies that emphasize
culture. An API key is optional (raises rate limits); set THEMUSE_API_KEY to
use one. Filters by location so India roles surface.
"""

from __future__ import annotations

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

API = "https://www.themuse.com/api/public/jobs"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    max_pages = int(source_config.get("max_pages", 3))
    locations = source_config.get("locations") or ["Bangalore, India", "Delhi, India"]
    categories = source_config.get("categories") or [
        "Human Resources and Recruitment",
        "Education",
        "Healthcare",
    ]
    api_key = source_config.get("api_key")

    jobs: list[Job] = []
    seen: set[str] = set()
    for page in range(0, max_pages):
        params = {"page": page, "location": locations, "category": categories}
        if api_key:
            params["api_key"] = api_key
        resp = http_get(API, params=params)
        if resp is None:
            break
        try:
            payload = resp.json()
        except ValueError:
            break
        results = payload.get("results", [])
        if not results:
            break
        for item in results:
            url = (item.get("refs") or {}).get("landing_page", "")
            if not url or url in seen:
                continue
            seen.add(url)
            locs = [loc.get("name", "") for loc in item.get("locations", [])]
            jobs.append(
                Job(
                    source="themuse",
                    title=item.get("name", ""),
                    company=(item.get("company") or {}).get("name", ""),
                    url=url,
                    location=", ".join(l for l in locs if l),
                    description=strip_html(item.get("contents", "")),
                    posted_at=parse_date(item.get("publication_date")),
                    tags=[c.get("name", "") for c in item.get("categories", [])],
                )
            )
    return jobs
