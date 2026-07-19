"""Generic RSS/Atom feed source.

Plug in ANY job feed — an NGO board's RSS, a company careers feed, or a
job-alert RSS — without a dedicated scraper. Configure under sources.rss.feeds
as a list of either URLs or {url, label, company} objects.

This is the ToS-safe way to include sites that have no open API (you subscribe
to their feed rather than scraping the site). Parsed with the standard library,
so no extra dependency.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

from ..config import SearchConfig
from ..models import Job
from .base import http_get, parse_date, strip_html

log = logging.getLogger("jobsearch.sources.rss")

_ATOM = "{http://www.w3.org/2005/Atom}"


def fetch(search: SearchConfig, source_config: dict) -> list[Job]:
    feeds = source_config.get("feeds", [])
    jobs: list[Job] = []
    for feed in feeds:
        if isinstance(feed, str):
            url, label, company = feed, "", ""
        else:
            url = feed.get("url", "")
            label = feed.get("label", "")
            company = feed.get("company", "")
        if not url:
            continue
        resp = http_get(url, headers={"Accept": "application/rss+xml, application/xml, text/xml"})
        if resp is None:
            continue
        try:
            root = ET.fromstring(resp.content)
        except ET.ParseError as exc:
            log.warning("RSS parse failed for %s: %s", url, exc)
            continue
        src = "rss" + (f":{label}" if label else "")
        jobs.extend(_parse_rss(root, src, company) or _parse_atom(root, src, company))
    return jobs


def _parse_rss(root: ET.Element, src: str, company: str) -> list[Job]:
    out: list[Job] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        out.append(
            Job(
                source=src,
                title=title,
                company=company or (item.findtext("author") or "").strip(),
                url=link,
                location=_guess_location(item),
                description=strip_html(item.findtext("description") or ""),
                posted_at=parse_date(item.findtext("pubDate")),
            )
        )
    return out


def _parse_atom(root: ET.Element, src: str, company: str) -> list[Job]:
    out: list[Job] = []
    for entry in root.findall(f".//{_ATOM}entry"):
        title = (entry.findtext(f"{_ATOM}title") or "").strip()
        link_el = entry.find(f"{_ATOM}link")
        link = link_el.get("href") if link_el is not None else ""
        if not title or not link:
            continue
        out.append(
            Job(
                source=src,
                title=title,
                company=company,
                url=link,
                description=strip_html(entry.findtext(f"{_ATOM}summary") or ""),
                posted_at=parse_date(entry.findtext(f"{_ATOM}updated")),
            )
        )
    return out


def _guess_location(item: ET.Element) -> str:
    # Some feeds include a <location> element; otherwise leave empty.
    for tag in ("location", "{http://www.w3.org/2005/Atom}location"):
        val = item.findtext(tag)
        if val:
            return val.strip()
    return ""
