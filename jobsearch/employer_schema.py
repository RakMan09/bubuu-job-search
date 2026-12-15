"""Read public JobPosting metadata from shortlisted official employer pages."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

from .sources.base import parse_date, posting_fields, strip_html

log = logging.getLogger("jobsearch.employer_schema")
USER_AGENT = "jobsearch-bot"
ALLOWED_HOSTS = {"jobs.lever.co", "jobs.eu.lever.co", "job-boards.greenhouse.io", "boards.greenhouse.io",
                 "jobs.ashbyhq.com", "apply.workable.com"}


class PostingParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.script: list[str] | None = None
        self.postings: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and str(dict(attrs).get("type") or "").lower() == "application/ld+json":
            self.script = []

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            try:
                self.postings.extend(_postings(json.loads("".join(self.script))))
            except (ValueError, RecursionError):
                pass
            self.script = None


def _postings(value):
    if isinstance(value, list):
        for entry in value:
            yield from _postings(entry)
    elif isinstance(value, dict):
        kinds = value.get("@type", [])
        if isinstance(kinds, str):
            kinds = [kinds]
        if isinstance(kinds, list) and any(str(kind).rsplit("/", 1)[-1] == "JobPosting" for kind in kinds):
            yield value
        for key in ("@graph", "mainEntity", "itemListElement", "item"):
            if key in value:
                yield from _postings(value[key])


def parse_posting(html: str) -> dict:
    parser = PostingParser()
    parser.feed(html)
    if len(parser.postings) != 1:
        return {}
    posting = parser.postings[0]
    return {key: posting[key] for key in (
        "baseSalary", "experienceRequirements", "jobLocation", "jobLocationType",
        "applicantLocationRequirements", "workHours", "datePosted", "validThrough", "employmentType",
    ) if key in posting}


def get_posting(url: str, robots: dict[str, RobotFileParser | None]) -> dict:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in ALLOWED_HOSTS:
        return {}
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
    try:
        if parts.netloc not in robots:
            response = requests.get(f"https://{parts.netloc}/robots.txt", headers=headers, timeout=8, allow_redirects=False)
            rule = None
            if response.ok and response.status_code == 200:
                rule = RobotFileParser()
                rule.parse(response.text.splitlines())
            robots[parts.netloc] = rule
        rule = robots[parts.netloc]
        if rule is None or not rule.can_fetch(USER_AGENT, url):
            return {}
        response = requests.get(url, headers=headers, timeout=8, allow_redirects=False)
        if response.status_code == 200 and len(response.content) <= 2_000_000:
            return parse_posting(response.text)
    except (requests.RequestException, ValueError):
        log.info("Employer detail metadata unavailable for %s", parts.netloc)
    return {}


def _items(value):
    return value if isinstance(value, list) else [value]


def _areas(value) -> list[str]:
    result = []
    for item in _items(value):
        if not isinstance(item, dict):
            continue
        address = item.get("address", item)
        if not isinstance(address, dict):
            continue
        parts = [address.get(key) for key in ("addressLocality", "addressRegion", "addressCountry")]
        names = [part.get("name") if isinstance(part, dict) else part for part in parts]
        text = ", ".join(name for name in names if isinstance(name, str) and name)
        label = text or item.get("name") or item.get("identifier")
        if isinstance(label, str) and label:
            result.append(label)
    return list(dict.fromkeys(result))


def apply_posting(job, posting: dict) -> bool:
    """Enrich a listing with publisher data. Return false for a declared expiry."""
    validity = posting.get("validThrough")
    expired = parse_date(validity)
    now = datetime.now(timezone.utc)
    if expired and (expired.date() < now.date() if isinstance(validity, str) and len(validity) == 10 else expired < now):
        return False

    salary = posting.get("baseSalary")
    if isinstance(salary, dict) and str(salary.get("currency", "")).upper() == "INR":
        value = salary.get("value")
        if isinstance(value, dict):
            unit = {"MONTH": "month", "YEAR": "year"}.get(str(value.get("unitText")).upper())
            lo, hi = value.get("minValue", value.get("value")), value.get("maxValue", value.get("value"))
            if unit and any(isinstance(amount, (float, int)) and amount > 0 for amount in (lo, hi)):
                if lo == hi:
                    job.salary = f"INR {lo:,} per {unit}"
                elif lo is None:
                    job.salary = f"Up to INR {hi:,} per {unit}"
                elif hi is None:
                    job.salary = f"From INR {lo:,} per {unit}"
                elif all(isinstance(amount, (float, int)) and amount > 0 for amount in (lo, hi)):
                    job.salary = f"INR {lo:,}–{hi:,} per {unit}"
                if job.salary and job.salary.startswith(("INR", "Up to INR", "From INR")):
                    job.structured_fields["pay"] = job.salary

    requirement = posting.get("experienceRequirements")
    if isinstance(requirement, dict) and isinstance(months := requirement.get("monthsOfExperience"), (int, float)) and months >= 0:
        job.reported_experience = f"Minimum {months:g} months of experience" if months < 100 else f"Minimum {months / 12:g} years of experience"
        job.structured_fields["experience"] = job.reported_experience
    elif isinstance(requirement, str) and requirement.strip():
        job.reported_experience = strip_html(requirement)
        job.structured_fields["experience"] = job.reported_experience

    places = _areas(posting.get("jobLocation"))
    remote_areas = _areas(posting.get("applicantLocationRequirements"))
    remote_mode = any(str(mode).upper() == "TELECOMMUTE" for mode in _items(posting.get("jobLocationType")))
    if remote_mode:
        job.remote = True
        job.structured_fields["work_mode"] = "Remote (TELECOMMUTE)"
        if remote_areas:
            job.location = "Remote · " + " / ".join(remote_areas)
    if places and not (remote_mode and remote_areas):
        job.location = " / ".join(places)
    if (places or remote_mode and remote_areas) and job.location:
        job.structured_fields["location"] = job.location

    if isinstance(posting.get("workHours"), str):
        job.structured_fields["workweek"] = strip_html(posting["workHours"])
    if fields := posting_fields(posting.get("datePosted")):
        job.posted_at = fields["posted_at"]
        job.posted_date_only = fields["posted_date_only"]
        job.posted_at_estimated = False
        job.structured_fields["posted_at"] = posting["datePosted"]
    types = [kind.replace("_", " ").title() for kind in _items(posting.get("employmentType")) if isinstance(kind, str)]
    if types:
        job.employment_type = " / ".join(types)
        job.structured_fields["employment_type"] = job.employment_type
    return True
