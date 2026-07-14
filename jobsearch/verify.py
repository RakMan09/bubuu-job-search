"""Concurrent verification that application links are still live.

Verification is deliberately lenient: many job boards (LinkedIn, Indeed,
Glassdoor) block automated requests with 403/429/999, which does NOT mean the
posting is gone. Only clearly-dead links (404/410/451 or a DNS/connection
failure) are marked broken; ambiguous responses are left as "unverified" and
kept. Sets ``job.link_ok`` to True / False / None.
"""

from __future__ import annotations

import concurrent.futures as cf
import logging

import requests

from .models import Job
from .sources.base import USER_AGENT

log = logging.getLogger("jobsearch.verify")

DEAD_STATUSES = {404, 410, 451}
_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,*/*",
}


def _check_one(url: str, timeout: int) -> bool | None:
    if not url:
        return False
    try:
        resp = requests.head(url, headers=_HEADERS, timeout=timeout, allow_redirects=True)
        if resp.status_code == 405 or resp.status_code >= 500:
            resp = requests.get(url, headers=_HEADERS, timeout=timeout, allow_redirects=True, stream=True)
        code = resp.status_code
        if code in DEAD_STATUSES:
            return False
        if code < 400:
            return True
        # 401/403/429/999/other: blocked or ambiguous — don't claim it's dead.
        return None
    except requests.exceptions.ConnectionError:
        return False  # DNS failure / connection refused → treat as dead
    except requests.RequestException:
        return None  # timeout / other transient issue → unverified


def verify_links(jobs: list[Job], max_workers: int = 16, timeout: int = 10) -> tuple[int, int]:
    """Populate ``job.link_ok`` for each job. Returns (checked, dead) counts."""
    dead = 0
    with cf.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(_check_one, j.url, timeout): j for j in jobs}
        for fut in cf.as_completed(futures):
            job = futures[fut]
            try:
                job.link_ok = fut.result()
            except Exception:
                job.link_ok = None
            if job.link_ok is False:
                dead += 1
    log.info("Verified %d links (%d dead).", len(jobs), dead)
    return len(jobs), dead
