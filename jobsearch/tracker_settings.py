"""Read private tracker search settings and prepare extractor feedback locally."""

from __future__ import annotations

import base64
import json
import logging
import os
import subprocess

import requests

from .config import Config
from .review_feedback import write as write_review_feedback

REPO = "RakMan09/bubuu-job-tracker-data"
log = logging.getLogger(__name__)


def _github(path: str, token: str) -> dict:
    if token:
        response = requests.get(
            f"https://api.github.com/{path}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            timeout=10,
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise ValueError("Private GitHub endpoint unavailable.")
        return response.json()
    result = subprocess.run(
        ["gh", "api", path], check=True, capture_output=True, text=True, timeout=10,
    )
    return json.loads(result.stdout)


def load(config: Config) -> None:
    """Fall back to the configured profile if GitHub is unavailable."""
    token = os.environ.get("JOB_TRACKER_READ_TOKEN", "")
    try:
        api = f"repos/{REPO}"
        if _github(api, token).get("private") is not True:
            raise ValueError("The tracker repository must be private.")
        file = _github(f"{api}/contents/tracker.json", token)
        if file.get("encoding") != "base64" or not 0 < file.get("size", 0) <= 950000:
            raise ValueError("Tracker settings are unreadable.")
        data = json.loads(base64.b64decode(file["content"]))
        if data.get("version") != 1:
            raise ValueError("Unsupported tracker format.")
        settings = data["settings"].get("search")
        if isinstance(settings, dict):
            apply(config, settings)
            log.info("Loaded private dashboard search settings.")
    except (OSError, ValueError, AttributeError, KeyError, TypeError, subprocess.SubprocessError, requests.RequestException):
        log.warning("Private dashboard settings unavailable. Using config.yaml.")
        return

    try:
        if count := write_review_feedback(data):
            log.info("Saved %d verified review discrepancies for local extractor evaluation.", count)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        log.warning("Could not update local extractor review feedback.")


def apply(config: Config, settings: dict) -> None:
    hr = config.raw["hr"]
    numeric = {
        "minimumTakeHome": ("minimum_take_home", 0),
        "sixDayMinimumTakeHome": ("six_day_minimum_take_home", 0),
        "targetPay": ("score_target_pay", 1),
    }
    for field, (setting, minimum) in numeric.items():
        value = settings.get(field)
        if type(value) is int and minimum <= value <= 10_000_000:
            hr[setting] = value
    hr["six_day_minimum_take_home"] = max(hr["minimum_take_home"], hr["six_day_minimum_take_home"])

    titles = settings.get("titles")
    if not isinstance(titles, list) or not 1 <= len(titles) <= 40:
        return
    if any(not isinstance(title, str) or not 1 <= len(title.strip()) <= 90 for title in titles):
        return
    previous = config.search.keyword_clusters
    configured = {role.casefold(): role for role in previous}
    chosen = {}
    for title in titles:
        folded = title.strip().casefold()
        chosen.setdefault(folded, configured.get(folded, title.strip()))
    if set(chosen) == set(configured):
        return

    active = list(chosen.values())
    config.search.keyword_clusters = {title: previous.get(title, []) for title in active}
    extra = [title for title in active if title not in previous]
    other_roles = []
    families = {name: [role for role in roles if role in active] for name, roles in hr["role_families"].items()}
    for title in active:
        if not any(title in roles for roles in families.values()):
            other_roles.append(title)
    if other_roles:
        families["Other roles"] = other_roles
    hr["role_families"] = {name: roles for name, roles in families.items() if roles}
    hr["active_titles"] = active
    aliases = {alias for values in config.search.keyword_clusters.values() for alias in values}

    jobspy = config.sources.get("jobspy", {})
    if jobspy:
        related = [term for term in jobspy.get("related_queries", []) if term in aliases]
        jobspy["queries"] = [*active, *related]
        jobspy["remote_queries"] = [f"remote {title}" for title in active]
    for provider in ("adzuna", "jooble", "careerjet", "jsearch"):
        options = config.sources.get(provider)
        if not options:
            continue
        old_queries = options.get("queries", [])
        # Retain broad existing queries that cover a selected title.
        queries = [query for query in old_queries if any(query.casefold() in title.casefold() for title in active)]
        uncovered = [title for title in active if not any(query.casefold() in title.casefold() for query in queries)]
        options["queries"] = list(dict.fromkeys([*queries, *extra, *uncovered]))
