"""Data models for jobs and scoring results."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

_WHITESPACE = re.compile(r"\s+")


def _norm(text: Optional[str]) -> str:
    if not text:
        return ""
    return _WHITESPACE.sub(" ", text).strip().lower()


@dataclass
class Job:
    """A normalized job posting from any source."""

    source: str
    title: str
    company: str
    url: str
    location: str = ""
    description: str = ""
    posted_at: Optional[datetime] = None
    salary: str = ""
    remote: Optional[bool] = None
    tags: list[str] = field(default_factory=list)

    # Populated by the scoring stage.
    score: int = 0
    matched_keywords: list[str] = field(default_factory=list)
    matched_clusters: list[str] = field(default_factory=list)
    location_ok: bool = False
    title_matched: bool = False
    excluded: bool = False
    technical: bool = False
    match_level: str = ""
    rationale: str = ""
    region: str = ""
    experience_years: Optional[int] = None
    link_ok: Optional[bool] = None
    ai_fit: str = ""
    ai_reason: str = ""
    ai_relevant: bool = True
    semantic_score: Optional[int] = None
    reported_experience: str = ""
    summary_only: bool = False
    employer_watch: str = ""
    employment_type: str = ""
    structured_fields: dict[str, str] = field(default_factory=dict)
    posted_date_only: bool = False
    posted_at_estimated: bool = False

    @property
    def fingerprint(self) -> str:
        """Stable id used for de-duplication across runs and sources.

        Two postings that share a company + title + location are treated as
        the same opening even when scraped from different portals.
        """
        basis = f"{_norm(self.company)}|{_norm(self.title)}|{_norm(self.location)}"
        return hashlib.sha1(basis.encode("utf-8")).hexdigest()

    def to_row(self) -> dict[str, Any]:
        return {
            "fingerprint": self.fingerprint,
            "source": self.source,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "url": self.url,
            "salary": self.salary,
            "remote": self.remote,
            "posted_at": self.posted_at.date().isoformat() if self.posted_at else "",
            "score": self.score,
            "match_level": self.match_level,
            "region": self.region,
            "min_experience": self.experience_years,
            "rationale": self.rationale,
            "link_ok": self.link_ok,
            "matched_clusters": ", ".join(self.matched_clusters),
            "matched_keywords": ", ".join(self.matched_keywords),
            "tags": ", ".join(self.tags),
        }
