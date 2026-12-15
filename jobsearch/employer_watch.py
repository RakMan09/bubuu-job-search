"""Fetch configured employer boards and cache selected posting metadata."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import time

from . import employer_schema
from .config import Config
from .hr import excluded_title, region_for, title_match, words
from .models import Job
from .sources import REGISTRY, smartrecruiters

log = logging.getLogger("jobsearch.employer_watch")
BOARD_KEYS = {
    "lever": "companies", "workable": "accounts", "greenhouse": "boards",
    "ashby": "orgs", "smartrecruiters": "companies",
}
COUNTRY_HINT = re.compile(r"\b(?:india|worldwide|work from anywhere)\b", re.I)


def _in_market(job: Job, config: Config) -> bool:
    region = region_for(job, config)
    if region in config.search.regions:
        return True
    components = re.split(r"[,/·]", job.location)
    in_india = (
        bool(COUNTRY_HINT.search(words(job.location)))
        or any(part.strip().upper() == "IN" for part in components)
        or words(job.location) in {"global", "anywhere"}
    )
    if region == "Remote" and not in_india:
        # The country must be stated by the employer for an international board.
        return False
    return in_india and bool(region)


def collect(config: Config) -> tuple[list[Job], list[dict]]:
    watch = config.raw.get("employer_watchlist", {})
    if not watch.get("employers"):
        return [], []
    now = datetime.now(timezone.utc)
    limit = int(watch.get("detail_requests_per_scan", 12))
    max_age = int(watch.get("max_age_days", config.search.max_age_days))
    cutoff = now - timedelta(days=max_age) if max_age > 0 else None
    detail_count = 0
    robots = {}
    path = Path(watch.get("cache", "output/hr/employer-evidence.sqlite"))
    path.parent.mkdir(parents=True, exist_ok=True)
    results = []
    jobs = []

    with sqlite3.connect(path) as cache:
        cache.execute("""CREATE TABLE IF NOT EXISTS evidence (
            url TEXT PRIMARY KEY, expires REAL NOT NULL, data TEXT NOT NULL
        )""")
        cache.execute("DELETE FROM evidence WHERE expires < ?", (time(),))

        for employer in watch["employers"]:
            name, url = employer["name"], employer["url"]
            provider = employer.get("provider")
            report = {"name": name, "url": url, "category": employer["category"], "provider": provider,
                      "status": "manual" if not provider else "unavailable",
                      "checked_at": None, "listings": 0}
            results.append(report)
            if not provider:
                continue
            report["checked_at"] = now.isoformat(timespec="seconds")
            try:
                options = {BOARD_KEYS[provider]: [employer["board"]]}
                if provider == "smartrecruiters":
                    options["country"] = employer.get("country", "in")
                collection = REGISTRY[provider](config.search, options)
            except (KeyError, ValueError, TypeError) as exc:
                log.warning("Employer board %s could not be read: %s", name, exc)
                continue
            if not collection:
                log.warning("Employer board %s returned no records.", name)
                continue
            report["status"] = "checked"
            report["listings"] = len(collection)
            for job in collection:
                if not _in_market(job, config) or excluded_title(job.title, config):
                    continue
                category, _ = title_match(job.title, config.search.keyword_clusters)
                if not category:
                    continue
                job.company = name
                job.employer_watch = name
                if job.location:
                    job.structured_fields.setdefault("location", job.location)
                if job.employment_type:
                    job.structured_fields.setdefault("employment_type", job.employment_type)
                if job.posted_at:
                    job.structured_fields.setdefault("posted_at", job.posted_at.date().isoformat())

                is_smartrecruiters = provider == "smartrecruiters"
                if is_smartrecruiters and cutoff and job.posted_at and job.posted_at < cutoff:
                    continue
                if (is_smartrecruiters or employer.get("detail_schema")) and job.url:
                    cached = cache.execute("SELECT data FROM evidence WHERE url = ?", (job.url,)).fetchone()
                    if cached:
                        metadata = json.loads(cached[0])
                    elif detail_count < limit:
                        metadata = smartrecruiters.details(job) if is_smartrecruiters else employer_schema.get_posting(job.url, robots)
                        ttl = 24 * 3600 if metadata else 6 * 3600
                        cache.execute("INSERT OR REPLACE INTO evidence VALUES (?, ?, ?)",
                                      (job.url, time() + ttl, json.dumps(metadata)))
                        detail_count += 1
                    else:
                        metadata = {}
                    if is_smartrecruiters:
                        if not metadata:
                            report["status"] = "partial"
                            continue
                        if not metadata["active"]:
                            continue
                        job.description = metadata["description"]
                    elif metadata and (not employer_schema.apply_posting(job, metadata) or not _in_market(job, config)):
                        continue
                jobs.append(job)
        log.info("Employer watchlist read %d feeds, took %d detail requests, produced %d title and location matches.",
                 sum(row["status"] == "checked" for row in results), detail_count, len(jobs))
    return jobs, results
