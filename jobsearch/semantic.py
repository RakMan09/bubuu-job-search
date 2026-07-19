"""Optional semantic (embeddings) re-ranking.

Keyword matching is literal; embeddings rank by *meaning*, so a strongly
on-target role ranks above a keyword-coincidence even when the wording differs.
We embed a short description of the target profile once, embed each shortlisted
job, and blend the cosine similarity into the score.

- **Optional**: no-op unless enabled and an API key is set.
- **Cheap**: uses a small embeddings model; job vectors are cached by
  fingerprint so re-runs don't re-embed.
- **Fail-open**: any API/parse error leaves scores untouched.
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path

import requests

from .models import Job

log = logging.getLogger("jobsearch.semantic")

DEFAULT_URL = "https://api.openai.com/v1/embeddings"
DEFAULT_MODEL = "text-embedding-3-small"

_QUERY = (
    "Counselling / clinical psychologist, psychotherapist, counsellor, mental "
    "health therapist; EAP and corporate wellbeing; employee experience / people "
    "/ culture; learning & development and training / facilitation; behaviour, "
    "health and wellbeing coaching; sexual-health and relationship counselling; "
    "programme / policy / research roles in mental health. Entry-level (up to ~2 "
    "years) in Bangalore or Delhi-NCR or remote. Not software/data/engineering, "
    "not sales, not edtech admissions counselling."
)


def _embed(texts: list[str], api_key: str, model: str, url: str) -> list[list[float]]:
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": model, "input": texts},
        timeout=60,
    )
    resp.raise_for_status()
    return [d["embedding"] for d in resp.json()["data"]]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _chunks(items: list, n: int):
    for k in range(0, len(items), n):
        yield items[k:k + n]


def semantic_rerank(jobs: list[Job], profile: dict, cfg: dict,
                    cache_path: Path | None = None) -> bool:
    """Set job.semantic_score (0-100) and blend it into job.score. Returns True
    if embeddings actually ran."""
    api_key = cfg.get("api_key")
    if not api_key or not jobs:
        if not api_key:
            log.info("Semantic re-ranking skipped: OPENAI_API_KEY not configured.")
        return False

    model = cfg.get("model") or DEFAULT_MODEL
    url = cfg.get("base_url") or DEFAULT_URL
    weight = float(cfg.get("weight", 0.4))
    query = cfg.get("query") or _QUERY
    if profile.get("notes"):
        query = f"{query}\nCandidate: {profile.get('notes')}"

    cache: dict[str, list[float]] = {}
    if cache_path and Path(cache_path).exists():
        try:
            cache = json.loads(Path(cache_path).read_text())
        except (OSError, ValueError):
            cache = {}

    try:
        qvec = _embed([query], api_key, model, url)[0]
    except Exception as exc:
        log.warning("Semantic query embedding failed (%s); skipping.", exc)
        return False

    todo = [j for j in jobs if j.fingerprint not in cache]
    log.info("Semantic embedding %d job(s) (%d cached) with %s ...",
             len(todo), len(jobs) - len(todo), model)
    for group in _chunks(todo, 64):
        texts = [f"{j.title} at {j.company}. {(j.description or '')[:500]}" for j in group]
        try:
            vecs = _embed(texts, api_key, model, url)
        except Exception as exc:
            log.warning("Semantic embedding batch failed (%s); leaving unranked.", exc)
            continue
        for j, v in zip(group, vecs):
            cache[j.fingerprint] = v

    if cache_path:
        try:
            Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
            Path(cache_path).write_text(json.dumps(cache))
        except OSError:
            pass

    ran = False
    for j in jobs:
        v = cache.get(j.fingerprint)
        if not v:
            continue
        sim = max(0.0, _cosine(qvec, v))
        j.semantic_score = int(round(sim * 100))
        # Blend: keep it bounded 0-100.
        j.score = int(round(weight * j.semantic_score + (1 - weight) * j.score))
        j.score = max(0, min(100, j.score))
        ran = True
    return ran
