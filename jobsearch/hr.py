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
from zoneinfo import ZoneInfo

from .config import Config
from .hr_experience import Requirement, allows_candidate, band, requirement_from, requires_other_background
from .models import Job
from .scoring import FOREIGN_REMOTE
from .sources.base import posting_fields

log = logging.getLogger("jobsearch.hr")
INDIA_TIME = ZoneInfo("Asia/Kolkata")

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
WEEKDAY_COUNT = {"four": 4, "five": 5, "six": 6, "seven": 7, "thu": 4, "fri": 5, "sat": 6, "sun": 7}
WEEK = re.compile(
    r"\b([4-7]|four|five|six|seven)[ -]*days?\s*(?:a week|per week|/\s*week|work(?:ing|week)?\b)"
    r"|\b(?:working days|work days|workweek)\s*[:–-]?\s*([4-7]|four|five|six|seven)\s*days?\b"
    r"|\bmon(?:day)?\s*(?:to|[-–—])\s*(thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b"
    r"|\bworking days\s*[:–-]\s*([4-7]|four|five|six|seven)\b", re.I,
)
EXPECTATION = re.compile(
    r"\b(?:responsib|qualif|requir|experience|degree|skills?|manage|conduct|assist|coordinate|"
    r"source|screen|handle|support|maintain|counsel|onboarding|recruit|training)\w*\b", re.I,
)
CONTACT = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|(?<!\d)(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)")
REMOTE_LOCATION = re.compile(r"\b(?:remote|work from (?:home|anywhere)|wfh|worldwide)\b", re.I)
REMOTE_TITLE = re.compile(r"\b(?:remote|work from home|wfh)\b", re.I)
REMOTE_DESCRIPTION = re.compile(r"\b(?:fully remote|100% remote|remote only|work from anywhere|work location\s*[:–-]\s*(?:remote|work from home)|work mode\s*[:–-]\s*remote)\b", re.I)
HYBRID = re.compile(r"\b(?:hybrid|on[ -]?site|in[ -]office)\b", re.I)
NO_LOCATION = {"", "in", "india", "pan india", "all india", "not specified", "unspecified", "not disclosed", "n a", "na", "unknown", "location unspecified"}
FOREIGN_RESTRICTION = re.compile(r"\b(?:us only|uk only|(?:must|need to) (?:be based|reside|live) in (?:the )?(?:us|usa|uk|united states|united kingdom|canada|europe|australia))\b", re.I)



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
            days = int(token) if token.isdigit() else WEEKDAY_COUNT.get(token, WEEKDAY_COUNT.get(token[:3]))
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


def region_for(job: Job, config: Config) -> str:
    location = words(job.location)
    title = words(job.title)
    local_mode = HYBRID.search(job.location) or HYBRID.search(job.title) or HYBRID.search(job.structured_fields.get("work_mode", ""))
    if not local_mode and config.search.remote_ok and (
        job.remote is True or REMOTE_LOCATION.search(job.location) or REMOTE_TITLE.search(job.title)
        or REMOTE_DESCRIPTION.search(job.description)
    ):
        foreign = FOREIGN_REMOTE | {"us", "uk", "australia", "dubai", "united arab emirates", "singapore"}
        if FOREIGN_RESTRICTION.search(job.description) or any(
            re.search(rf"\b{re.escape(words(marker))}\b", location) for marker in foreign
        ):
            return ""
        return "Remote"
    for region, aliases in config.search.regions.items():
        if any(re.search(rf"\b{re.escape(words(alias))}\b", location) for alias in aliases):
            return region
    if location in NO_LOCATION:
        # A title can name a city even if the board did not populate its location field.
        for region, aliases in config.search.regions.items():
            if any(re.search(rf"\b{re.escape(words(alias))}\b", title) for alias in aliases):
                return region
        return "Location Unspecified"
    return ""


def family_for(role: str, config: Config) -> str:
    return next((family for family, roles in config.raw["hr"].get("role_families", {}).items() if role in roles), "Other roles")


def experience_fields(requirement: Requirement | None) -> dict:
    minimum = requirement.minimum if requirement else None
    return {
        "experience": minimum,
        "experience_max": requirement.maximum if requirement else None,
        "experience_open": requirement.open_ended if requirement else False,
        "experience_band": band(minimum),
    }


def excluded_title(title: str, config: Config) -> bool:
    normalized = words(title)
    return any(
        re.search(rf"\b{re.escape(words(excluded))}\b", normalized)
        for excluded in config.search.exclude_keywords
    )


def score_job(row: dict, target_pay: int) -> dict:
    pay = row["pay"] or {}
    lower = pay.get("min")
    salary = lower if lower is not None else pay.get("max") or 0
    extra = max(0, salary - target_pay)
    pay_points = 26 * min(1, salary / target_pay) + 14 * extra / (extra + target_pay)
    if pay.get("basis") != "take-home":
        pay_points *= .7
    if lower is None:
        pay_points *= .5

    minimum = row["experience"]
    maximum = row["experience_max"]
    if minimum is None:
        experience_points = 4
    elif minimum <= 1:
        experience_points = 20 if maximum is None or maximum >= 1 else 16
    elif minimum < 2:
        experience_points = 12
    else:
        experience_points = 8
    breakdown = {
        "pay": round(pay_points),
        "workweek": {5: 25, 4: 22, 6: 5}.get(row["working_days"], 8),
        "experience": experience_points,
        "location": {"Remote": 15, "Delhi": 12, "Gurgaon": 9, "Noida": 6, "Nearby NCR": 3}.get(row["region"], 0),
    }
    return {"score": sum(breakdown.values()), "score_breakdown": breakdown}


def evidence_record(kind: str, value: str, url: str) -> dict:
    return {"kind": kind, "text": CONTACT.sub("[contact omitted]", " ".join(value.split()))[:220], "url": url}


def posting_value(posted: datetime | None, date_only: bool) -> str:
    if posted is None:
        return ""
    if date_only or posted.tzinfo is None:
        return posted.date().isoformat()
    return posted.astimezone(INDIA_TIME).isoformat(timespec="milliseconds")


def listing_evidence(job: Job, lines: list[str], pay_text: str, schedule: str, requirement: Requirement | None) -> dict:
    evidence = {}
    for field, value in (
        ("location", job.location),
        ("pay", pay_text),
        ("workweek", schedule),
        ("posted_at", posting_value(job.posted_at, job.posted_date_only)),
        ("employment_type", job.employment_type),
        ("work_mode", job.structured_fields.get("work_mode") or ("Remote" if job.remote is True else "")),
    ):
        structured = job.structured_fields.get(field) or ""
        text = value or structured
        kind = "Employer structured data" if structured and (not value or value in structured) else "Posting text"
        if field in {"location", "posted_at", "employment_type", "work_mode"} or field == "pay" and value == job.salary:
            if kind == "Posting text":
                kind = "Listing field"
        if field == "posted_at":
            if structured:
                kind = "Employer structured data"
            elif job.posted_at_estimated:
                kind = "Source listing date estimate"
        if text:
            evidence[field] = evidence_record(kind, text, job.url)
    if requirement:
        structured = job.structured_fields.get("experience") or ""
        reported = job.reported_experience
        description_match = next((line for line in lines if requirement_from("", [line], "") == requirement), "")
        if reported and requirement_from(reported, [], "") == requirement:
            evidence["experience"] = evidence_record("Employer structured data" if structured else "Listing field", reported, job.url)
        elif description_match:
            evidence["experience"] = evidence_record("Posting text", description_match, job.url)
        elif requirement_from("", [], job.url) == requirement:
            evidence["experience"] = evidence_record("Listing URL", "Experience range shown in the original listing URL", job.url)
    elif note := next((line for line in lines if re.search(r"\b(?:clinical hours|counselling hours|counseling hours)\b", line, re.I)), None):
        evidence["experience"] = evidence_record("Posting text", note, job.url)
    return evidence


def legacy_evidence(row: dict) -> dict:
    evidence = {
        field: evidence_record("Saved listing field", text, row["url"])
        for field, text in (("pay", row.get("pay_text")), ("workweek", row.get("schedule")),
                            ("location", row.get("location")), ("posted_at", row.get("posted_at")))
        if text
    }
    if row.get("experience") is not None:
        observations = row.get("expectations", [])
        for line in observations:
            requirement = requirement_from("", [line], "")
            if requirement and (requirement.minimum, requirement.maximum) == (row["experience"], row.get("experience_max")):
                evidence["experience"] = evidence_record("Saved posting text", line, row["url"])
                break
        else:
            requirement = requirement_from("", [], row["url"])
            if requirement and (requirement.minimum, requirement.maximum) == (row["experience"], row.get("experience_max")):
                evidence["experience"] = evidence_record("Listing URL", "Experience range shown in the original listing URL", row["url"])
    return evidence


def normalize_feed(data: dict, config: Config) -> dict:
    """Apply current eligibility and labels to both new and previously saved rows."""
    normalized = []
    hr_config = config.raw["hr"]
    live_preferences = "active_titles" in hr_config
    target_pay = (hr_config.get("score_target_pay") if live_preferences else data.get("score_target_pay"))
    target_pay = target_pay or hr_config.get("score_target_pay", 40000)
    active_titles = hr_config.get("active_titles", data.get("active_titles"))
    families = hr_config.get("role_families", {})
    if active_titles and not live_preferences:
        families = data.get("role_families", families)
    for existing in data["jobs"]:
        row = dict(existing)
        if (active_titles and row["role"] not in active_titles) or excluded_title(row["title"], config):
            continue
        lines = row.get("expectations", [])
        if "experience_band" not in row:
            requirement = requirement_from("", lines, row.get("url", ""))
            # Old snapshots only retained snippets and the previously parsed
            # minimum. Keep that minimum when no stronger evidence survives.
            previous_minimum = row.get("experience")
            if requirement is None and previous_minimum is not None:
                requirement = Requirement(previous_minimum, open_ended=bool(previous_minimum))
            row.update(experience_fields(requirement))
            if row.get("region") not in {"Remote", "Location Unspecified"}:
                region = region_for(Job(row["source"], row["title"], row["company"], row["url"], row["location"]), config)
                if not region:
                    continue
                row["region"] = region
        if not allows_candidate(row["experience"], row["experience_max"]) or requires_other_background(lines):
            continue
        row["role_family"] = next((family for family, roles in families.items() if row["role"] in roles), "Other roles")
        # Earlier snapshots used Jooble's last-update field as a posting date.
        if row["source"] == "jooble" and "posted_at_estimated" not in row:
            row["posted_at"] = ""
            row["evidence"] = {key: field for key, field in row.get("evidence", {}).items() if key != "posted_at"}
        fields = posting_fields(row.get("posted_at"))
        row["posted_at"] = posting_value(fields.get("posted_at"), fields.get("posted_date_only", False))
        row.setdefault(
            "posted_at_estimated",
            row["source"] in {"adzuna", "glassdoor", "google"} or row["source"].startswith("lever:"),
        )
        row.setdefault("evidence", legacy_evidence(row))
        if row["source"] == "adzuna":
            row["adzuna_attribution"] = True
        row.update(score_job(row, target_pay))
        normalized.append(row)
    return {
        **data,
        "score_target_pay": target_pay,
        "employer_watchlist": data.get("employer_watchlist", []),
        "role_families": families,
        "jobs": sorted(normalized, key=rank, reverse=True),
    }


def acceptable_workweek(days: int | None, pay: dict | None, confirmed: bool, config: Config) -> bool:
    if days == 7:
        return False
    if days == 6:
        return bool(confirmed and pay and pay["min"] >= config.raw["hr"]["six_day_minimum_take_home"])
    return True


def preserve_posting_time(row: dict, other: dict) -> None:
    current, alternative = row.get("posted_at", ""), other.get("posted_at", "")
    if not alternative:
        return
    estimate = other.get("posted_at_estimated", False)
    finer = len(current) == 10 and len(alternative) > 10 and current == alternative[:10]
    if not current or (not estimate and (row.get("posted_at_estimated") or finer)):
        row.update(posted_at=alternative, posted_at_estimated=estimate)
        evidence = dict(row.get("evidence", {}))
        if other_evidence := other.get("evidence", {}).get("posted_at"):
            evidence["posted_at"] = other_evidence
            if other.get("adzuna_attribution") or other.get("source") == "adzuna":
                row["adzuna_attribution"] = True
        else:
            evidence.pop("posted_at", None)
        row["evidence"] = evidence


def preserve_details(row: dict, old: dict, config: Config) -> dict | None:
    if identity(row) != identity(old):
        return row
    row["evidence"] = dict(row.get("evidence", {}))
    other_evidence = old.get("evidence", {})
    preserve_posting_time(row, old)

    def pay_quality(listing):
        pay = listing.get("pay") or {}
        return (
            bool(pay), listing["pay_confirmed"], pay.get("basis") == "take-home", pay.get("min") is not None,
            listing.get("evidence", {}).get("pay", {}).get("kind") == "Employer structured data",
        )

    def copy_evidence(field):
        if field in other_evidence:
            row["evidence"][field] = other_evidence[field]
            if old.get("adzuna_attribution") or old["source"] == "adzuna":
                row["adzuna_attribution"] = True

    if pay_quality(old) > pay_quality(row):
        row.update({field: old[field] for field in ("pay", "pay_text", "pay_confirmed")})
        copy_evidence("pay")
    if row["working_days"] is None and not row["schedule"]:
        row.update({field: old[field] for field in ("working_days", "schedule")})
        copy_evidence("workweek")
    if row["experience"] is None:
        row.update({field: old[field] for field in ("experience", "experience_max", "experience_open", "experience_band")})
        copy_evidence("experience")
    if not row["expectations"] and old["expectations"]:
        row["expectations"] = old["expectations"]
        if old.get("adzuna_attribution") or old["source"] == "adzuna":
            row["adzuna_attribution"] = True
    if not acceptable_workweek(row["working_days"], row["pay"], row["pay_confirmed"], config):
        return None
    row.update(score_job(row, config.raw["hr"].get("score_target_pay", 40000)))
    return row


def evaluate(job: Job, config: Config) -> dict | None:
    if excluded_title(job.title, config):
        return None
    role, alias = title_match(job.title, config.search.keyword_clusters)
    region = region_for(job, config)
    url = urlsplit(job.url)
    if not role or not region or url.scheme not in {"https", "http"} or not url.hostname or url.username:
        return None

    # Prefer an explicitly stated net amount. Keep structured and gross
    # figures as advertised only, even when their normalized value is high.
    lines = clauses(job.description)
    requirement = requirement_from(job.reported_experience, lines, job.url)
    experience = experience_fields(requirement)
    if not allows_candidate(experience["experience"], experience["experience_max"]) or requires_other_background(lines):
        return None
    pay = [(item, data) for item in [job.salary, *lines] if (data := monthly_salary(item))]
    evidence, amount = min(
        pay,
        default=("", None),
        key=lambda p: (p[1]["basis"] != "take-home",
                       p[0] != job.structured_fields.get("pay"), p[1]["min"] or 0),
    )
    take_home = amount and amount["basis"] == "take-home"
    minimum = int(config.raw["hr"]["minimum_take_home"])
    if take_home and amount["min"] is not None and amount["min"] <= minimum:
        return None
    if amount and amount["max"] is not None and amount["max"] <= minimum:
        return None
    confirmed = bool(take_home and amount["min"] is not None and amount["min"] > minimum)
    structured_days, structured_schedule = workweek(job.structured_fields.get("workweek", ""))
    days, schedule = (structured_days, structured_schedule) if structured_schedule else workweek(job.description)
    if not acceptable_workweek(days, amount, confirmed, config):
        return None

    snippets = [
        CONTACT.sub("[contact omitted]", line)[:220] for line in lines
        if 24 <= len(line) <= 320 and EXPECTATION.search(line) and not PAY.search(line)
    ]
    row = {
        "title": job.title,
        "company": job.company,
        "role": role,
        "role_family": family_for(role, config),
        "title_match": "Target title" if words(alias) == words(role) else "Related title",
        "region": region,
        "location": job.location,
        "url": job.url,
        "source": job.source.removeprefix("jobspy:"),
        "adzuna_attribution": job.source == "adzuna",
        "employer_watch": job.employer_watch,
        "employment_type": job.employment_type,
        "evidence": listing_evidence(job, lines, evidence or job.salary, schedule, requirement),
        "posted_at": posting_value(job.posted_at, job.posted_date_only),
        "posted_at_estimated": job.posted_at_estimated,
        "pay": amount,
        "pay_text": CONTACT.sub("[contact omitted]", evidence or job.salary)[:180],
        "pay_confirmed": confirmed,
        "working_days": days,
        "schedule": schedule,
        **experience,
        "expectations": list(dict.fromkeys(snippets))[:2],
    }
    row.update(score_job(row, config.raw["hr"].get("score_target_pay", 40000)))
    return row


def rank(row: dict) -> tuple:
    return row["posted_at"], row["score"]


def match_quality(row: dict) -> tuple:
    return (
        row["score"],
        (row["pay"] or {}).get("min") or 0,
        row["pay_confirmed"],
        row["title_match"] == "Target title",
        row["posted_at"],
    )


def identity(row: dict) -> tuple:
    company = re.sub(r"\s+(?:private limited|pvt ltd|limited|ltd|inc|llc)$", "", words(row["company"]))
    return company, words(row["title"]), row["region"], row["url"] if not company else ""


def snapshot(raw: list[Job], config: Config, watchlist: list[dict] | None = None) -> Path | None:
    """Refresh the local publishable snapshot. Preserve it during an empty scan."""
    from .cli import _row_expired, _too_old

    if not raw:
        log.error("No source returned listings. The last snapshot was preserved.")
        return None
    now = datetime.now(timezone.utc)
    watch_age = int(config.raw.get("employer_watchlist", {}).get("max_age_days", config.search.max_age_days))
    checked_boards = {entry["name"] for entry in watchlist or [] if entry["status"] == "checked"}

    def age_limit(watched: str) -> int:
        return watch_age if watched else config.search.max_age_days

    def retained(row: dict) -> bool:
        age = age_limit(row.get("employer_watch", ""))
        return not _row_expired(row, age) and date.fromisoformat(row["last_seen"]) >= now.date() - timedelta(days=age)
    path = Path(config.raw["hr"]["snapshot"])
    if path.exists():
        previous = json.loads(path.read_text())
        previous["active_titles"] = config.raw["hr"].get("active_titles")
        previous["score_target_pay"] = config.raw["hr"].get("score_target_pay")
        prior = normalize_feed(previous, config)["jobs"]
        minimum_pay = config.raw["hr"]["minimum_take_home"]
        eligible = []
        for row in prior:
            pay = row.get("pay") or {}
            if pay.get("max") is not None and pay["max"] <= minimum_pay:
                continue
            if pay.get("basis") == "take-home" and pay.get("min") is not None and pay["min"] <= minimum_pay:
                continue
            row["pay_confirmed"] = bool(pay.get("basis") == "take-home" and pay.get("min") is not None)
            if acceptable_workweek(row.get("working_days"), pay, row["pay_confirmed"], config):
                eligible.append(row)
        prior = eligible
    else:
        prior = []
    prior_by_url = {row["url"]: row for row in prior if retained(row)}
    rows = {}
    seen_urls = {job.url for job in raw if job.url}
    for row in prior:
        if (
            row["url"] not in seen_urls and row.get("employer_watch") not in checked_boards
            and retained(row)
        ):
            rows[identity(row)] = row

    def quality(row: dict) -> tuple:
        return (
            bool(row.get("employer_watch")),
            row["source"] == "linkedin",
            row["pay_confirmed"],
            row["working_days"] is not None,
            len(row["expectations"]),
            match_quality(row),
        )

    fresh = {}
    for job in raw:
        if _too_old(job, age_limit(job.employer_watch)):
            continue
        try:
            row = evaluate(job, config)
            if row and (earlier := prior_by_url.get(job.url)) and row["source"] == earlier["source"]:
                if job.summary_only:
                    row = preserve_details(row, earlier, config)
                elif identity(row) == identity(earlier):
                    preserve_posting_time(row, earlier)
        except (ValueError, OverflowError) as exc:
            log.warning("Skipping malformed posting %r: %s", job.title, exc)
            continue
        if row:
            row["last_seen"] = now.date().isoformat()
            key = identity(row)
            previous = fresh.get(key) or rows.get(key)
            if previous:
                preferred, other = sorted((row, previous), key=quality, reverse=True)
                if preferred["source"] != other["source"]:
                    row = preserve_details(dict(preferred), other, config)
                    if row is None:
                        fresh.pop(key, None)
                        rows.pop(key, None)
                        continue
                    row["last_seen"] = now.date().isoformat()
                elif key in fresh:
                    row = preferred
                    preserve_posting_time(row, other)
            fresh[key] = row
    rows.update(fresh)
    data = {
        "updated_at": now.isoformat(timespec="seconds"),
        "minimum_take_home": config.raw["hr"]["minimum_take_home"],
        "six_day_minimum_take_home": config.raw["hr"]["six_day_minimum_take_home"],
        "sources": dict(sorted(Counter(job.source.removeprefix("jobspy:") for job in raw).items())),
        "employer_watchlist": [
            {**entry, "matches": sum(row.get("employer_watch") == entry["name"] for row in rows.values())}
            for entry in watchlist or []
        ],
        "score_target_pay": config.raw["hr"].get("score_target_pay", 40000),
        "active_titles": config.raw["hr"].get("active_titles"),
        "role_families": config.raw["hr"].get("role_families", {}),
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
