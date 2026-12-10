"""Delhi NCR role matching and evidence-based pay and schedule ranking."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from decimal import Decimal
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import unescape
from itertools import chain
from pathlib import Path
from urllib.parse import urlsplit

from .config import Config
from .models import Job
from .scoring import min_required_experience

log = logging.getLogger("jobsearch.hr")

AMOUNT = r"(\d[\d,]*(?:\.\d+)?)[ \t]*(lakhs?|lacs?|lpa|k)?"
SALARY = re.compile(
    r"(?P<currency>₹|\binr\b|\brs\.?)?\s*" + AMOUNT
    + r"(?:\s*(?:[-–—]|\bto\b)\s*(?:₹|inr|rs\.?)?\s*" + AMOUNT + r")?"
    + r"\s*(?P<suffix>₹|\binr\b|\brs\.?)?"
    + r"\s*(?P<period>/?\s*(?:per\s+|p\.?\s*)?(?:months?|monthly|mo|annum|years?|yearly|annually|lpa|m)\b)?",
    re.I,
)
NET = re.compile(r"\b(?:take[ -]?home|in[ -]?hand|net (?:pay|salary)|after (?:tax(?:es)?|deductions))\b", re.I)
PAY = re.compile(r"\b(?:salary|stipend|gross|ctc|compensation|pay)\b|₹|\binr\b|\brs\.", re.I)
ESTIMATE = re.compile(r"\b(?:estimated|predicted|not disclosed|negotiable only)\b", re.I)
WEEK = re.compile(
    r"\b([56]|five|six)[ -]*days?\s*(?:a week|per week|/\s*week|work(?:ing|week)?\b)"
    r"|\b(?:working days|work days|workweek)\s*[:–-]?\s*([56]|five|six)\s*days?\b"
    r"|\bmon(?:day)?\s*(?:to|[-–—])\s*(fri(?:day)?|sat(?:urday)?)\b"
    r"|\bworking days\s*[:–-]\s*([56]|five|six)\b", re.I,
)
EXPECTATION = re.compile(
    r"\b(?:responsib|qualif|requir|experience|degree|skills?|manage|conduct|assist|coordinate|"
    r"source|screen|handle|support|maintain|counsel|onboarding|recruit|training)\w*\b", re.I,
)
CONTACT = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|(?<!\d)(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)")
REMOTE_ONLY = re.compile(r"\b(?:fully remote|100% remote|remote only|work from anywhere|pan india)\b", re.I)


def words(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.lower().replace("&", " and ")))


def clauses(value: str) -> list[str]:
    value = unescape(re.sub(r"</(?:li|p|div|br)\s*>|<br\s*/?>", "\n", value, flags=re.I))
    value = re.sub(r"<[^>]+>", " ", value)
    return [
        text for part in re.split(r"[\n•;]+|(?<=[.!?])\s+(?=[A-Z])", value)
        if (text := " ".join(part.split()))
    ]


def monthly_salary(text: str) -> dict | None:
    """Only normalize identifiable monthly or yearly INR amounts."""
    if not text or ESTIMATE.search(text) or not (NET.search(text) or PAY.search(text)):
        return None
    if re.search(r"\b(?:usd|eur|gbp|aed|hourly|daily|weekly|per hour|per day|per week)\b|[$€£]", text, re.I):
        return None
    for match in SALARY.finditer(text):
        currency, low, low_unit, high, high_unit, suffix, period = match.groups()
        period = (period or "").lower()
        low_unit, high_unit = (low_unit or "").lower(), (high_unit or "").lower()
        unit = high_unit or low_unit
        if unit.startswith(("lakh", "lac", "lpa")) and any(
            Decimal(value.replace(",", "")) >= 1000 for value in (low, high) if value
        ):
            continue  # The posting combines a full rupee amount with a lakh multiplier.
        yearly = re.search(r"annum|year|lpa|annually", period) or unit.startswith(("lakh", "lac", "lpa"))
        if (
            not (yearly or "month" in period or re.fullmatch(r"[ /p.]*m(?:o)?", period))
            or not (currency or suffix or unit or NET.search(text) or re.search(r"\b(?:ctc|salary|stipend)\b", text, re.I))
        ):
            continue

        def convert(amount: str, suffix: str) -> float:
            scale = 100000 if suffix.startswith(("lakh", "lac", "lpa")) else 1000 if suffix == "k" else 1
            return float(round(Decimal(amount.replace(",", "")) * scale / (12 if yearly else 1), 2))

        prefix = text[max(0, match.start() - 24):match.start()]
        capped = re.search(r"(?:up to|upto|max(?:imum)?\s*[:]?)\s*$", prefix, re.I)
        open_ended = re.search(r"(?:at least|starting at|from|minimum\s*[:]?)\s*$", prefix, re.I)
        lo = convert(low, low_unit or unit)
        hi = convert(high, high_unit or unit) if high else lo
        if lo <= 0 or hi < lo:
            continue
        has_net = bool(NET.search(text))
        has_gross = bool(re.search(r"\b(?:gross|ctc)\b", text, re.I))
        if has_net and has_gross:
            # Mixed figures often occur on the same line. Do not attach a CTC
            # amount to a nearby take-home phrase.
            continue
        return {
            "basis": "take-home" if has_net else "advertised",
            "min": None if capped else lo,
            "max": None if open_ended and not high else hi,
        }
    return None


def workweek(description: str) -> tuple[int | None, str]:
    evidence = {}
    for line in clauses(description):
        if re.search(r"\b(?:alternate saturdays?|rotational offs?|5\.5\s*days?|5\s*(?:[-–/]|to|or)\s*6)\b", line, re.I):
            return None, "Variable schedule"
        for match in WEEK.finditer(line):
            token = next(group for group in match.groups() if group).lower()
            days = 5 if token.startswith(("5", "fi", "fr")) else 6
            evidence[days] = CONTACT.sub("[contact omitted]", match.group(0))
    if len(evidence) != 1:
        return None, "Conflicting schedule" if evidence else ""
    return next(iter(evidence.items()))


def title_match(title: str, roles: dict[str, list[str]]) -> tuple[str, str]:
    normalized = words(title)
    candidates = (
        (len(words(alias)), role, alias)
        for role, aliases in roles.items()
        for alias in chain([role], aliases)
        if re.search(rf"\b{re.escape(words(alias))}\b", normalized)
    )
    _, role, alias = max(candidates, default=(0, "", ""))
    return role, alias


def region_for(location: str, regions: dict[str, list[str]]) -> str:
    if not location or REMOTE_ONLY.search(location) or words(location) in {"remote", "india", "remote india"}:
        return ""
    normalized = words(location)
    for region, aliases in regions.items():
        if any(re.search(rf"\b{re.escape(words(alias))}\b", normalized) for alias in aliases):
            return region
    return ""


def evaluate(job: Job, config: Config) -> dict | None:
    title = words(job.title)
    if any(re.search(rf"\b{re.escape(words(excluded))}\b", title) for excluded in config.search.exclude_keywords):
        return None
    role, alias = title_match(job.title, config.search.keyword_clusters)
    region = region_for(job.location, config.search.regions)
    url = urlsplit(job.url)
    if not role or not region or url.scheme not in {"https", "http"} or not url.hostname or url.username:
        return None

    # Prefer an explicitly stated net amount. Keep structured and gross
    # figures as advertised only, even when their normalized value is high.
    lines = clauses(job.description)
    pay = [(item, data) for item in [job.salary, *lines] if (data := monthly_salary(item))]
    evidence, amount = min(
        pay,
        default=("", None),
        key=lambda p: (p[1]["basis"] != "take-home", p[1]["min"] or 0),
    )
    take_home = amount and amount["basis"] == "take-home"
    minimum = int(config.raw["hr"]["minimum_take_home"])
    if take_home and amount["min"] is not None and amount["min"] <= minimum:
        return None
    if amount and amount["max"] is not None and amount["max"] <= minimum:
        return None
    confirmed = bool(take_home and amount["min"] is not None and amount["min"] > minimum)
    days, schedule = workweek(job.description)
    if days == 6 and not (confirmed and amount["min"] >= int(config.raw["hr"]["six_day_minimum_take_home"])):
        return None

    snippets = [
        CONTACT.sub("[contact omitted]", line)[:220] for line in lines
        if 24 <= len(line) <= 320 and EXPECTATION.search(line) and not PAY.search(line)
    ]
    return {
        "title": job.title,
        "company": job.company,
        "role": role,
        "title_match": "Target title" if words(alias) == words(role) else "Related title",
        "region": region,
        "location": job.location,
        "url": job.url,
        "source": job.source.removeprefix("jobspy:"),
        "posted_at": job.posted_at.date().isoformat() if job.posted_at else "",
        "pay": amount,
        "pay_text": CONTACT.sub("[contact omitted]", evidence or job.salary)[:180],
        "pay_confirmed": confirmed,
        "working_days": days,
        "schedule": schedule,
        "experience": min_required_experience(job.description),
        "expectations": list(dict.fromkeys(snippets))[:2],
    }


def rank(row: dict) -> tuple:
    return (
        {5: 2, None: 1, 6: 0}[row["working_days"]],
        row["pay_confirmed"],
        (row["pay"] or {}).get("min") or 0,
        row["title_match"] == "Target title",
        row["posted_at"],
    )


def identity(row: dict) -> tuple:
    return words(row["company"]), words(row["title"]), row["region"], row["url"] if not row["company"] else ""


def snapshot(raw: list[Job], config: Config) -> Path | None:
    """Refresh the local publishable snapshot. Preserve it during an empty scan."""
    from .cli import _row_expired, _too_old

    if not raw:
        log.error("No source returned listings. The last snapshot was preserved.")
        return None
    now = datetime.now(timezone.utc)
    cutoff = now.date() - timedelta(days=config.search.max_age_days)
    path = Path(config.raw["hr"]["snapshot"])
    prior = json.loads(path.read_text())["jobs"] if path.exists() else []
    rows = {}
    seen_urls = {job.url for job in raw if job.url}
    for row in prior:
        if (
            row["url"] not in seen_urls and not _row_expired(row, config.search.max_age_days)
            and date.fromisoformat(row["last_seen"]) >= cutoff
        ):
            rows[identity(row)] = row
    def quality(row: dict) -> tuple:
        return row["pay_confirmed"], row["working_days"] is not None, len(row["expectations"]), rank(row)

    fresh = {}
    for job in raw:
        if _too_old(job, config.search.max_age_days):
            continue
        try:
            row = evaluate(job, config)
        except (ValueError, OverflowError) as exc:
            log.warning("Skipping malformed posting %r: %s", job.title, exc)
            continue
        if row:
            row["last_seen"] = now.date().isoformat()
            key = identity(row)
            if key not in fresh or quality(row) > quality(fresh[key]):
                fresh[key] = row
    rows.update(fresh)
    data = {
        "updated_at": now.isoformat(timespec="seconds"),
        "minimum_take_home": config.raw["hr"]["minimum_take_home"],
        "six_day_minimum_take_home": config.raw["hr"]["six_day_minimum_take_home"],
        "sources": dict(sorted(Counter(job.source.removeprefix("jobspy:") for job in raw).items())),
        "jobs": sorted(rows.values(), key=rank, reverse=True),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as handle:
        temporary = Path(handle.name)
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(temporary, path)
    log.info("Search found %d matching jobs this scan. Snapshot has %d jobs at %s.", len(fresh), len(rows), path)
    return path
