"""Jooble API — global job aggregator with good India coverage.

Free API key (instant) at https://jooble.org/api/about. Set JOOBLE_API_KEY or
put it in config. Skipped gracefully without a key.
"""

from __future__ import annotations

import logging

import requests

from ..config import SearchConfig
from ..models import Job
from .base import USER_AGENT, log as base_log, strip_html

log = logging.getLogger("jobsearch.sources.jooble")

API = "https://jooble.org/api/"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    api_key = source_config.get("api_key")
    if not api_key:
        log.info("Jooble skipped: api_key (JOOBLE_API_KEY) not configured.")
        return []

    locations = source_config.get("locations") or [source_config.get("location", "Bangalore, India")]
    queries = source_config.get("queries") or _default_queries(search)

    jobs: list[Job] = []
    seen: set[str] = set()
    for location in locations:
        for q in queries:
            try:
                resp = requests.post(
                    API + api_key,
                    json={"keywords": q, "location": location},
                    headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
                    timeout=25,
                )
                if resp.status_code >= 400:
                    base_log.warning("Jooble POST -> HTTP %s", resp.status_code)
                    # A failure on the very first call is almost always an
                    # invalid/expired key — stop instead of repeating it for
                    # every remaining location x query combination.
                    if not jobs and location == locations[0] and q == queries[0]:
                        log.warning(
                            "Jooble request failed (HTTP %s) on the first call — "
                            "JOOBLE_API_KEY is likely invalid or expired. Get a "
                            "fresh one at https://jooble.org/api/about. Skipping Jooble.",
                            resp.status_code,
                        )
                        return []
                    continue
                payload = resp.json()
            except (requests.RequestException, ValueError) as exc:
                base_log.warning("Jooble query %r @ %r failed (%s)", q, location, type(exc).__name__)
                continue
            for item in payload.get("jobs", []) or []:
                url = item.get("link", "")
                if url in seen:
                    continue
                seen.add(url)
                loc = item.get("location", "") or ""
                jobs.append(
                    Job(
                        source="jooble",
                        title=item.get("title", ""),
                        company=item.get("company", "") or "",
                        url=url,
                        location=loc,
                        description=strip_html(item.get("snippet", "")),
                        # Jooble exposes last edit time rather than publication time.
                        salary=item.get("salary", "") or "",
                        remote="remote" in loc.lower(),
                    )
                )
    return jobs


def _default_queries(search: SearchConfig) -> list[str]:
    return [kws[0] for kws in search.keyword_clusters.values() if kws]
