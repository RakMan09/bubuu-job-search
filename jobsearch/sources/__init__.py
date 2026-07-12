"""Job source plugins.

Each source exposes ``fetch(search, source_config) -> list[Job]`` and is
registered in ``REGISTRY`` under a stable name that matches the key used in
``config.yaml``.
"""

from __future__ import annotations

from typing import Callable

from ..config import SearchConfig
from ..models import Job
from . import (
    adzuna,
    arbeitnow,
    ashby,
    greenhouse,
    jobicy,
    jobspy_source,
    lever,
    remoteok,
    remotive,
)

FetchFn = Callable[[SearchConfig, dict], list[Job]]

REGISTRY: dict[str, FetchFn] = {
    "remoteok": remoteok.fetch,
    "remotive": remotive.fetch,
    "arbeitnow": arbeitnow.fetch,
    "jobicy": jobicy.fetch,
    "adzuna": adzuna.fetch,
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "ashby": ashby.fetch,
    "jobspy": jobspy_source.fetch,
}
