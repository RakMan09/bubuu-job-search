"""Shared HTTP helpers and matching utilities for sources."""

from __future__ import annotations

import logging
import re
from html import unescape
from datetime import date, datetime, timezone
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

    def _do() -> requests.Response:
        return requests.get(url, params=params, headers=hdrs, timeout=DEFAULT_TIMEOUT)

    try:
        resp = _do()
    except requests.exceptions.SSLError as exc:
        # A TLS certificate failure usually means a corporate VPN/proxy. Enable
        # the OS trust store (once) and retry — this self-heals VPN machines
        # without affecting machines that don't need it.
        from ..nettrust import recover_from_ssl_error

        if recover_from_ssl_error():
            log.info("Retrying %s via the OS trust store ...", url)
            try:
                resp = _do()
            except Exception as exc2:
                _warn_ssl(url, exc2)
                return None
        else:
            _warn_ssl(url, exc)
            return None
    except requests.RequestException as exc:
        log.warning("GET %s failed: %s", url, exc)
        return None

    if resp.status_code >= 400:
        log.warning("GET %s -> HTTP %s", url, resp.status_code)
        return None
    return resp


_SSL_HINTED = False


def _warn_ssl(url: str, exc: Exception) -> None:
    global _SSL_HINTED
    log.warning("GET %s failed (SSL): %s", url, exc)
    if not _SSL_HINTED:
        _SSL_HINTED = True
        log.warning(
            "TLS verification still failing after trying the OS trust store. "
            "Behind a corporate VPN? Ensure `truststore` is installed "
            "(`pip install truststore`). Otherwise disconnect the VPN, or point "
            "SSL_CERT_FILE at a bundle containing your company's root CA."
        )


def strip_html(text: Optional[str]) -> str:
    if not text:
        return ""
    text = unescape(text)
    text = re.sub(r"</(?:li|p|div|h[1-6]|ul|ol)>|<br\s*/?>", "\n", text, flags=re.I)
    return _TAG_RE.sub(" ", text).strip()


def parse_date(value: Any) -> Optional[datetime]:
    if not value or isinstance(value, bool):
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


def posting_fields(value: Any, *, estimated: bool = False) -> dict:
    """Keep source date precision and omit times without a known timezone."""
    if isinstance(value, (date, datetime)):
        value = value.isoformat()
    if isinstance(value, str) and not re.match(
        r"^\s*(?:\d{4}-\d{1,2}-\d{1,2}\b|\d{4}-\d{1,2}-\d{1,2}T|(?:[a-z]{3},\s*)?\d{1,2}\s+[a-z]{3}\s+\d{4}\b)",
        value, flags=re.I,
    ):
        return {}
    posted = parse_date(value)
    if posted is None:
        return {}
    zoned_time = isinstance(value, (int, float)) or (
        isinstance(value, str) and re.search(r"\d{1,2}:\d{2}.*(?:Z|UTC|GMT|[+-]\d{2}:?\d{2})$", value.rstrip(), re.I)
    )
    return {"posted_at": posted, "posted_date_only": not zoned_time, "posted_at_estimated": estimated}


def title_matches_any(title: str, keywords: list[str]) -> bool:
    t = title.lower()
    return any(kw.lower() in t for kw in keywords)
