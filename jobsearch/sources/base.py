"""Shared HTTP helpers and matching utilities for sources."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Optional

import requests
from dateutil import parser as dtparser

log = logging.getLogger("jobsearch.sources")

USER_AGENT = "jobsearch-bot/0.1 (+https://github.com/)"
DEFAULT_TIMEOUT = 25

_TAG_RE = re.compile(r"<[^>]+>")


def http_get(url: str, params: Optional[dict] = None, headers: Optional[dict] = None) -> Optional[requests.Response]:
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    try:
        resp = requests.get(url, params=params, headers=hdrs, timeout=DEFAULT_TIMEOUT)
        if resp.status_code >= 400:
            log.warning("GET %s -> HTTP %s", url, resp.status_code)
            return None
        return resp
    except requests.exceptions.SSLError as exc:
        _warn_ssl(url, exc)
        return None
    except requests.RequestException as exc:
        log.warning("GET %s failed: %s", url, exc)
        return None


_SSL_HINTED = False


def _warn_ssl(url: str, exc: Exception) -> None:
    global _SSL_HINTED
    log.warning("GET %s failed (SSL): %s", url, exc)
    if not _SSL_HINTED:
        _SSL_HINTED = True
        log.warning(
            "TLS verification failed for every request — this usually means a "
            "corporate VPN/proxy. Fix: `pip install truststore` (Python 3.10+), "
            "which makes Python trust your OS certificates. Or disconnect the VPN."
        )


def strip_html(text: Optional[str]) -> str:
    if not text:
        return ""
    return _TAG_RE.sub(" ", text).replace("&nbsp;", " ").strip()


def parse_date(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, (int, float)):
        # Some APIs (e.g. Lever) return epoch milliseconds, not seconds.
        if value > 1e11:
            value = value / 1000
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        dt = dtparser.parse(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, OverflowError, TypeError):
        return None


def title_matches_any(title: str, keywords: list[str]) -> bool:
    t = title.lower()
    return any(kw.lower() in t for kw in keywords)
