"""Shared decision store used by both the web server and the CLI.

Two backends:
- **SQLite** (default): the local ``jobs.db`` — perfect for the local-tunnel
  model, and durable anywhere the file persists.
- **Turso / libSQL** (optional): set ``TURSO_DATABASE_URL`` + ``TURSO_AUTH_TOKEN``
  to store decisions in a free hosted SQLite-compatible database. Use this so an
  always-on free host (Render/Koyeb/etc., whose disk is ephemeral) keeps the
  other person's Apply/Save/Not-interested decisions durably — and so a local
  ``run`` can read them to auto-suppress rejected roles.

Both backends expose the same methods: ``get_decisions``, ``set_decision``,
``clear_hidden``, ``reset_decisions``, ``get_suppressed_ids``.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .storage import Store

_SCHEMA_STMTS = [
    """CREATE TABLE IF NOT EXISTS decisions (
        job_id TEXT PRIMARY KEY, applied INTEGER DEFAULT 0, saved INTEGER DEFAULT 0,
        hidden INTEGER DEFAULT 0, reason TEXT, applied_at TEXT, updated_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS feedback (
        job_id TEXT PRIMARY KEY, reason TEXT, recorded_at TEXT)""",
]


def open_decision_store(db_path: str | os.PathLike[str]):
    url = os.environ.get("TURSO_DATABASE_URL")
    token = os.environ.get("TURSO_AUTH_TOKEN")
    if url and token:
        return TursoStore(url, token)
    return Store(Path(db_path))


class TursoStore:
    """Decision store backed by a Turso/libSQL database over its HTTP API."""

    def __init__(self, url: str, token: str):
        import requests  # local import keeps requests optional elsewhere

        self._requests = requests
        base = url.strip()
        base = base.replace("libsql://", "https://").rstrip("/")
        self.endpoint = f"{base}/v2/pipeline"
        self.token = token
        for stmt in _SCHEMA_STMTS:
            self._execute(stmt)

    # -- context manager (parity with Store) --
    def __enter__(self) -> "TursoStore":
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def close(self) -> None:
        pass

    # -- low-level HTTP execute --
    def _execute(self, sql: str, args: list[Any] | None = None) -> list[dict]:
        stmt: dict[str, Any] = {"sql": sql}
        if args is not None:
            stmt["args"] = [self._arg(a) for a in args]
        body = {"requests": [{"type": "execute", "stmt": stmt}, {"type": "close"}]}
        resp = self._requests.post(
            self.endpoint,
            headers={"Authorization": f"Bearer {self.token}"},
            json=body,
            timeout=25,
        )
        resp.raise_for_status()
        data = resp.json()
        result = data["results"][0]
        if result.get("type") != "ok":
            raise RuntimeError(f"Turso error: {result}")
        res = result["response"]["result"]
        cols = [c["name"] for c in res.get("cols", [])]
        rows = []
        for raw in res.get("rows", []):
            rows.append({cols[i]: self._val(cell) for i, cell in enumerate(raw)})
        return rows

    @staticmethod
    def _arg(value: Any) -> dict:
        if value is None:
            return {"type": "null"}
        if isinstance(value, bool):
            return {"type": "integer", "value": str(int(value))}
        if isinstance(value, int):
            return {"type": "integer", "value": str(value)}
        return {"type": "text", "value": str(value)}

    @staticmethod
    def _val(cell: dict) -> Any:
        if cell.get("type") == "null":
            return None
        v = cell.get("value")
        if cell.get("type") == "integer":
            try:
                return int(v)
            except (TypeError, ValueError):
                return 0
        return v

    # -- decision API (mirrors storage.Store) --
    def get_decisions(self) -> dict[str, dict]:
        rows = self._execute("SELECT job_id, applied, saved, hidden, reason, applied_at FROM decisions")
        return {
            r["job_id"]: {
                "applied": bool(r["applied"]),
                "saved": bool(r["saved"]),
                "hidden": bool(r["hidden"]),
                "reason": r["reason"] or "",
                "appliedAt": r["applied_at"],
            }
            for r in rows
        }

    def set_decision(self, job_id: str, patch: dict) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        existing = self._execute(
            "SELECT applied, saved, hidden, reason, applied_at FROM decisions WHERE job_id = ?",
            [job_id],
        )
        state = {"applied": 0, "saved": 0, "hidden": 0, "reason": None, "applied_at": None}
        if existing:
            state.update({k: existing[0][k] for k in ("applied", "saved", "hidden", "reason", "applied_at")})
        for f in ("applied", "saved", "hidden"):
            if f in patch:
                state[f] = 1 if patch[f] else 0
        if "reason" in patch:
            state["reason"] = (patch["reason"] or "").strip() or None
        if patch.get("applied") and not state["applied_at"]:
            state["applied_at"] = now
        if "applied" in patch and not patch["applied"]:
            state["applied_at"] = None
        self._execute(
            """INSERT INTO decisions (job_id, applied, saved, hidden, reason, applied_at, updated_at)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(job_id) DO UPDATE SET applied=excluded.applied, saved=excluded.saved,
                 hidden=excluded.hidden, reason=excluded.reason, applied_at=excluded.applied_at,
                 updated_at=excluded.updated_at""",
            [job_id, state["applied"], state["saved"], state["hidden"], state["reason"],
             state["applied_at"], now],
        )
        return {
            "applied": bool(state["applied"]),
            "saved": bool(state["saved"]),
            "hidden": bool(state["hidden"]),
            "reason": state["reason"] or "",
            "appliedAt": state["applied_at"],
        }

    def clear_hidden(self) -> int:
        now = datetime.now(timezone.utc).isoformat()
        hidden = self._execute("SELECT job_id, reason FROM decisions WHERE hidden = 1")
        for r in hidden:
            self._execute(
                """INSERT INTO feedback (job_id, reason, recorded_at) VALUES (?,?,?)
                   ON CONFLICT(job_id) DO UPDATE SET reason=excluded.reason, recorded_at=excluded.recorded_at""",
                [r["job_id"], r["reason"], now],
            )
        self._execute("UPDATE decisions SET hidden = 0, reason = NULL WHERE hidden = 1")
        self._execute("DELETE FROM decisions WHERE applied = 0 AND saved = 0 AND hidden = 0")
        return len(hidden)

    def reset_decisions(self) -> None:
        self._execute("DELETE FROM decisions")

    def get_suppressed_ids(self) -> set[str]:
        ids = {r["job_id"] for r in self._execute("SELECT job_id FROM feedback")}
        ids |= {r["job_id"] for r in self._execute("SELECT job_id FROM decisions WHERE hidden = 1")}
        return ids
