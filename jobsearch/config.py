"""Configuration loading and typed access."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# Supports ${VAR} and ${VAR:-default} (env var wins, else the committed default).
_ENV_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def _expand_env(value: Any) -> Any:
    """Recursively expand ``${VAR}`` / ``${VAR:-default}`` references."""
    if isinstance(value, str):
        def repl(match: re.Match[str]) -> str:
            var, default = match.group(1), match.group(2)
            return os.environ.get(var) or (default or "")

        return _ENV_PATTERN.sub(repl, value)
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    return value


@dataclass
class SearchConfig:
    keyword_clusters: dict[str, list[str]] = field(default_factory=dict)
    locations: list[str] = field(default_factory=list)
    regions: dict[str, list[str]] = field(default_factory=dict)
    exclude_keywords: list[str] = field(default_factory=list)
    exclude_companies: list[str] = field(default_factory=list)
    remote_exclude_markers: list[str] = field(default_factory=list)
    remote_ok: bool = True
    require_title_match: bool = True
    regions_only: bool = False
    max_experience_years: int | None = None
    min_score: int = 20
    max_age_days: int = 45

    @property
    def all_keywords(self) -> list[str]:
        seen: list[str] = []
        for kws in self.keyword_clusters.values():
            for kw in kws:
                if kw not in seen:
                    seen.append(kw)
        return seen


@dataclass
class Config:
    profile: dict[str, Any]
    search: SearchConfig
    sources: dict[str, dict[str, Any]]
    output: dict[str, Any]
    notify: dict[str, Any]
    raw: dict[str, Any]

    def source_enabled(self, name: str) -> bool:
        cfg = self.sources.get(name, {})
        return bool(cfg.get("enabled", False))

    def source_config(self, name: str) -> dict[str, Any]:
        return self.sources.get(name, {})


def load_config(path: str | os.PathLike[str]) -> Config:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Config file not found: {p}")
    data = yaml.safe_load(p.read_text()) or {}
    data = _expand_env(data)

    search_raw = data.get("search", {})
    search = SearchConfig(
        keyword_clusters=search_raw.get("keyword_clusters", {}),
        locations=search_raw.get("locations", []),
        regions=search_raw.get("regions", {}),
        exclude_keywords=search_raw.get("exclude_keywords", []),
        exclude_companies=search_raw.get("exclude_companies", []),
        remote_exclude_markers=search_raw.get("remote_exclude_markers", []),
        remote_ok=search_raw.get("remote_ok", True),
        require_title_match=search_raw.get("require_title_match", True),
        regions_only=search_raw.get("regions_only", False),
        max_experience_years=search_raw.get("max_experience_years"),
        min_score=search_raw.get("min_score", 20),
        max_age_days=search_raw.get("max_age_days", 45),
    )

    sources = data.get("sources", {})
    if data.get("hr") and "jobspy" in sources:
        jobspy = sources["jobspy"]
        jobspy.setdefault("queries", list(search.keyword_clusters) + jobspy.get("related_queries", []))

    return Config(
        profile=data.get("profile", {}),
        search=search,
        sources=sources,
        output=data.get("output", {"dir": "output", "formats": ["csv", "json", "html"]}),
        notify=data.get("notify", {}),
        raw=data,
    )
