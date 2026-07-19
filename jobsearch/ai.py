"""Optional AI re-ranking of the keyword-filtered candidates.

After the deterministic keyword/rules filter narrows the pool, this asks an
OpenAI model to judge each remaining posting against the candidate's actual
profile — catching things keywords can't (e.g. distinguishing a genuine
counselling role from an edtech "academic counselor" sales job, or judging
whether an L&D role is psychology-relevant).

Design principles:
- **Optional**: does nothing unless enabled and OPENAI_API_KEY is set.
- **Cheap**: only runs on the already-filtered candidates, batched, and cached
  by fingerprint so re-runs don't re-call the API.
- **Fail-open**: any API/parse error leaves jobs untouched (never drops the
  whole list because the AI hiccuped).

Uses the OpenAI REST API via ``requests`` (no extra SDK dependency).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import requests

from .models import Job

log = logging.getLogger("jobsearch.ai")

DEFAULT_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_MODEL = "gpt-4o-mini"

_SYSTEM = (
    "You screen job postings for fit to a specific candidate. Be strict: mark a "
    "posting irrelevant if it is outside the candidate's domain (e.g. software/data/"
    "sales/finance) or an obvious edtech admissions-sales role mislabelled as "
    "'counsellor'. Respond ONLY with JSON of the form "
    '{"results":[{"i":<index>,"relevant":true|false,"fit":"High|Medium|Low",'
    '"reason":"<=16 words"}]} with one entry per job.'
)


def _profile_text(profile: dict) -> str:
    parts = [
        f"Name/headline: {profile.get('headline') or profile.get('name', 'Candidate')}",
        f"Notes: {profile.get('notes', '')}".strip(),
        "Target roles: counselling/clinical psychology, psychotherapy, EAP & "
        "corporate wellbeing, employee experience/people, L&D & training, "
        "behaviour/health/wellbeing coaching, sexual-health counselling, "
        "programme/policy/research in mental health.",
        "Hard constraints: entry-level to ~2 years' experience; Bangalore or "
        "Delhi-NCR or remote; NOT technical (SQL/engineering/data), NOT pure "
        "sales, NOT edtech admissions/enrolment counselling.",
    ]
    return "\n".join(p for p in parts if p)


def _classify(batch: list[Job], profile_txt: str, api_key: str, model: str, url: str) -> dict[int, dict]:
    lines = []
    for i, j in enumerate(batch):
        desc = (j.description or "")[:500]
        lines.append(f"i={i} | {j.title} @ {j.company} ({j.location})\n{desc}")
    user = f"Candidate profile:\n{profile_txt}\n\nJobs:\n" + "\n\n".join(lines)
    body = {
        "model": model,
        "messages": [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=body,
        timeout=60,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    out: dict[int, dict] = {}
    for r in data.get("results", []):
        try:
            out[int(r["i"])] = r
        except (KeyError, ValueError, TypeError):
            continue
    return out


def _chunks(items: list, n: int):
    for k in range(0, len(items), n):
        yield items[k:k + n]


def ai_rank(jobs: list[Job], profile: dict, ai_cfg: dict, cache_path: Path | None = None) -> bool:
    """Annotate jobs with ai_fit / ai_reason / ai_relevant. Returns True if the
    AI actually ran (key present and at least attempted)."""
    api_key = ai_cfg.get("api_key")
    if not api_key:
        log.info("AI ranking skipped: OPENAI_API_KEY not configured.")
        return False
    if not jobs:
        return False

    model = ai_cfg.get("model") or DEFAULT_MODEL
    url = ai_cfg.get("base_url") or DEFAULT_URL
    batch_size = int(ai_cfg.get("batch_size", 10))

    cache: dict[str, dict] = {}
    if cache_path and Path(cache_path).exists():
        try:
            cache = json.loads(Path(cache_path).read_text())
        except (OSError, ValueError):
            cache = {}

    todo = [j for j in jobs if j.fingerprint not in cache]
    log.info("AI ranking %d candidate(s) (%d cached) with %s ...",
             len(todo), len(jobs) - len(todo), model)

    ran = False
    profile_txt = _profile_text(profile)
    for group in _chunks(todo, batch_size):
        try:
            verdicts = _classify(group, profile_txt, api_key, model, url)
            ran = True
        except Exception as exc:  # network / auth / parse — fail open
            log.warning("AI ranking call failed (%s); leaving these jobs unranked.", exc)
            continue
        for i, j in enumerate(group):
            v = verdicts.get(i)
            if v:
                cache[j.fingerprint] = {
                    "fit": str(v.get("fit", "")),
                    "reason": str(v.get("reason", "")),
                    "relevant": bool(v.get("relevant", True)),
                }

    if cache_path:
        try:
            Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
            Path(cache_path).write_text(json.dumps(cache))
        except OSError:
            pass

    for j in jobs:
        v = cache.get(j.fingerprint)
        if v:
            j.ai_fit = v.get("fit", "")
            j.ai_reason = v.get("reason", "")
            j.ai_relevant = bool(v.get("relevant", True))
    return ran
