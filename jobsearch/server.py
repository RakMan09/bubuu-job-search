"""FastAPI web app: serves the dashboard and stores decisions server-side.

Jobs are read from the JSON produced by ``jobsearch.cli run`` (default
``output/jobs.json``). Apply / Save / Not-interested decisions are persisted in
the SQLite database (``output/jobs.db``) — never in the visitor's browser — so a
helper on any device (even a slow one) can operate the list while all state
lives on the server.

Run locally:   python -m jobsearch.cli serve
Or with uvicorn / a host:   uvicorn jobsearch.server:app --host 0.0.0.0 --port 8000

Environment:
  JOBSEARCH_CONFIG   path to config.yaml   (default: config.yaml if present)
  JOBSEARCH_JOBS     path to jobs.json     (default: <output.dir>/jobs.json)
  JOBSEARCH_DB       path to sqlite db     (default: <output.dir>/jobs.db)
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

from . import report
from .decisions import open_decision_store
from .nettrust import enable_system_trust

log = logging.getLogger("jobsearch.server")

enable_system_trust()  # play nice with corporate VPN/proxy TLS inspection


def _paths() -> tuple[Path, Path, str]:
    output_dir = "output"
    name = "Job Search"
    cfg_path = os.environ.get("JOBSEARCH_CONFIG", "config.yaml")
    try:
        from .config import load_config

        cfg = load_config(cfg_path)
        output_dir = cfg.output.get("dir", "output")
        db_default = cfg.output.get("db", f"{output_dir}/jobs.db")
        name = cfg.profile.get("name", name)
    except Exception:
        db_default = f"{output_dir}/jobs.db"
    jobs_path = Path(os.environ.get("JOBSEARCH_JOBS", f"{output_dir}/jobs.json"))
    db_path = Path(os.environ.get("JOBSEARCH_DB", db_default))
    return jobs_path, db_path, name


def _load_jobs(jobs_path: Path) -> list[dict]:
    # A remote URL (e.g. raw GitHub) lets data refresh without redeploying the
    # server, so decisions stored in the container survive data updates.
    url = os.environ.get("JOBSEARCH_JOBS_URL")
    rows: list = []
    if url:
        try:
            import requests

            resp = requests.get(url, timeout=20)
            if resp.status_code < 400:
                rows = resp.json()
        except Exception as exc:  # network/parse — fall back to local file
            log.warning("Could not load jobs from URL (%s); trying local file.", exc)
    if not rows and jobs_path.exists():
        try:
            rows = json.loads(jobs_path.read_text())
        except (ValueError, OSError):
            rows = []
    if not isinstance(rows, list):
        rows = []
    payloads = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        try:
            payloads.append(report.payload_from_row(r))
        except Exception:  # never let one bad row break the page
            continue
    return payloads


def create_app() -> FastAPI:
    jobs_path, db_path, name = _paths()
    app = FastAPI(title="JobSearch Dashboard")

    def store():
        return open_decision_store(db_path)

    def _safe_decisions() -> dict:
        # Never let a decision-store hiccup (e.g. Turso token/network) take down
        # the page — fall back to no decisions and log it.
        try:
            with store() as st:
                return st.get_decisions()
        except Exception as exc:
            log.warning("Decision store unavailable (%s); rendering with none.", exc)
            return {}

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        payloads = _load_jobs(jobs_path)
        decisions = _safe_decisions()
        generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        html = report.render_dashboard(payloads, name, generated, api_base="/api", decisions=decisions)
        return HTMLResponse(html)

    @app.get("/api/jobs")
    def api_jobs() -> JSONResponse:
        return JSONResponse(_load_jobs(jobs_path))

    @app.get("/api/decisions")
    def api_decisions() -> JSONResponse:
        return JSONResponse(_safe_decisions())

    @app.post("/api/decisions/reset")
    def api_reset() -> JSONResponse:
        try:
            with store() as st:
                st.reset_decisions()
            return JSONResponse({"ok": True})
        except Exception as exc:
            log.warning("reset_decisions failed: %s", exc)
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=503)

    @app.post("/api/decisions/clear-hidden")
    def api_clear_hidden() -> JSONResponse:
        try:
            with store() as st:
                cleared = st.clear_hidden()
            return JSONResponse({"ok": True, "cleared": cleared})
        except Exception as exc:
            log.warning("clear_hidden failed: %s", exc)
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=503)

    @app.post("/api/decisions/{job_id}")
    def api_set_decision(job_id: str, patch: dict[str, Any] = Body(default={})) -> JSONResponse:
        try:
            with store() as st:
                state = st.set_decision(job_id, patch or {})
            return JSONResponse(state)
        except Exception as exc:
            log.warning("set_decision failed: %s", exc)
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=503)

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        store_ok = True
        try:
            with store() as st:
                st.get_decisions()
        except Exception:
            store_ok = False
        return JSONResponse({"ok": True, "jobs": len(_load_jobs(jobs_path)), "decision_store_ok": store_ok})

    return app


app = create_app()
