"""Persistent storage (SQLite) with de-duplication across runs."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .models import Job

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    fingerprint      TEXT PRIMARY KEY,
    source           TEXT,
    title            TEXT,
    company          TEXT,
    location         TEXT,
    url              TEXT,
    salary           TEXT,
    remote           INTEGER,
    posted_at        TEXT,
    score            INTEGER,
    matched_clusters TEXT,
    matched_keywords TEXT,
    tags             TEXT,
    status           TEXT DEFAULT 'new',
    first_seen       TEXT,
    last_seen        TEXT
);

CREATE TABLE IF NOT EXISTS decisions (
    job_id     TEXT PRIMARY KEY,
    applied    INTEGER DEFAULT 0,
    saved      INTEGER DEFAULT 0,
    hidden     INTEGER DEFAULT 0,
    reason     TEXT,
    applied_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS feedback (
    job_id     TEXT PRIMARY KEY,
    reason     TEXT,
    recorded_at TEXT
);
"""

_DECISION_FIELDS = ("applied", "saved", "hidden")


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        # Add columns introduced after a DB was first created.
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(decisions)")}
        if "reason" not in cols:
            self.conn.execute("ALTER TABLE decisions ADD COLUMN reason TEXT")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def upsert(self, jobs: Iterable[Job]) -> tuple[int, int]:
        """Insert new jobs, refresh existing. Returns (new_count, seen_count)."""
        now = datetime.now(timezone.utc).isoformat()
        new_count = 0
        seen_count = 0
        cur = self.conn.cursor()
        for job in jobs:
            row = job.to_row()
            existing = cur.execute(
                "SELECT fingerprint FROM jobs WHERE fingerprint = ?",
                (row["fingerprint"],),
            ).fetchone()
            if existing:
                cur.execute(
                    """UPDATE jobs SET last_seen = ?, score = ?, url = ?,
                       matched_clusters = ?, matched_keywords = ? WHERE fingerprint = ?""",
                    (
                        now,
                        row["score"],
                        row["url"],
                        row["matched_clusters"],
                        row["matched_keywords"],
                        row["fingerprint"],
                    ),
                )
                seen_count += 1
            else:
                cur.execute(
                    """INSERT INTO jobs (fingerprint, source, title, company, location,
                       url, salary, remote, posted_at, score, matched_clusters,
                       matched_keywords, tags, status, first_seen, last_seen)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        row["fingerprint"],
                        row["source"],
                        row["title"],
                        row["company"],
                        row["location"],
                        row["url"],
                        row["salary"],
                        1 if row["remote"] else 0,
                        row["posted_at"],
                        row["score"],
                        row["matched_clusters"],
                        row["matched_keywords"],
                        row["tags"],
                        "new",
                        now,
                        now,
                    ),
                )
                new_count += 1
        self.conn.commit()
        return new_count, seen_count

    def query(self, min_score: int = 0, only_new: bool = False, limit: int | None = None) -> list[dict]:
        sql = "SELECT * FROM jobs WHERE score >= ?"
        params: list[object] = [min_score]
        if only_new:
            sql += " AND status = 'new'"
        sql += " ORDER BY score DESC, first_seen DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    # ------------------------------------------------------------------
    # Server-side decisions (Apply / Save / Not-interested)
    # ------------------------------------------------------------------
    def get_decisions(self) -> dict[str, dict]:
        rows = self.conn.execute("SELECT * FROM decisions").fetchall()
        out: dict[str, dict] = {}
        for r in rows:
            out[r["job_id"]] = {
                "applied": bool(r["applied"]),
                "saved": bool(r["saved"]),
                "hidden": bool(r["hidden"]),
                "reason": r["reason"] or "",
                "appliedAt": r["applied_at"],
            }
        return out

    def set_decision(self, job_id: str, patch: dict) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.conn.cursor()
        existing = cur.execute(
            "SELECT applied, saved, hidden, reason, applied_at FROM decisions WHERE job_id = ?",
            (job_id,),
        ).fetchone()
        state = {"applied": 0, "saved": 0, "hidden": 0, "reason": None, "applied_at": None}
        if existing:
            state = {
                "applied": existing["applied"],
                "saved": existing["saved"],
                "hidden": existing["hidden"],
                "reason": existing["reason"],
                "applied_at": existing["applied_at"],
            }
        for f in _DECISION_FIELDS:
            if f in patch:
                state[f] = 1 if patch[f] else 0
        if "reason" in patch:
            state["reason"] = (patch["reason"] or "").strip() or None
        if patch.get("applied") and not state["applied_at"]:
            state["applied_at"] = now
        if "applied" in patch and not patch["applied"]:
            state["applied_at"] = None
        cur.execute(
            """INSERT INTO decisions (job_id, applied, saved, hidden, reason, applied_at, updated_at)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(job_id) DO UPDATE SET
                 applied=excluded.applied, saved=excluded.saved, hidden=excluded.hidden,
                 reason=excluded.reason, applied_at=excluded.applied_at, updated_at=excluded.updated_at""",
            (job_id, state["applied"], state["saved"], state["hidden"], state["reason"],
             state["applied_at"], now),
        )
        self.conn.commit()
        return {
            "applied": bool(state["applied"]),
            "saved": bool(state["saved"]),
            "hidden": bool(state["hidden"]),
            "reason": state["reason"] or "",
            "appliedAt": state["applied_at"],
        }

    def reset_decisions(self) -> None:
        self.conn.execute("DELETE FROM decisions")
        self.conn.commit()

    def clear_hidden(self) -> int:
        """Record 'not interested' jobs into feedback (so future runs suppress
        them), then clear the live marks. Returns count cleared."""
        now = datetime.now(timezone.utc).isoformat()
        hidden = self.conn.execute(
            "SELECT job_id, reason FROM decisions WHERE hidden = 1"
        ).fetchall()
        for r in hidden:
            self.conn.execute(
                """INSERT INTO feedback (job_id, reason, recorded_at) VALUES (?,?,?)
                   ON CONFLICT(job_id) DO UPDATE SET reason=excluded.reason,
                   recorded_at=excluded.recorded_at""",
                (r["job_id"], r["reason"], now),
            )
        self.conn.execute("UPDATE decisions SET hidden = 0, reason = NULL WHERE hidden = 1")
        self.conn.execute("DELETE FROM decisions WHERE applied = 0 AND saved = 0 AND hidden = 0")
        self.conn.commit()
        return len(hidden)

    def get_suppressed_ids(self) -> set[str]:
        """Fingerprints of jobs to hide from future runs: anything currently
        marked not-interested plus everything recorded in feedback."""
        ids = {r["job_id"] for r in self.conn.execute("SELECT job_id FROM feedback")}
        ids |= {r["job_id"] for r in self.conn.execute("SELECT job_id FROM decisions WHERE hidden = 1")}
        return ids

    def record_feedback(self, job_id: str, reason: str = "") -> None:
        self.conn.execute(
            """INSERT INTO feedback (job_id, reason, recorded_at) VALUES (?,?,?)
               ON CONFLICT(job_id) DO UPDATE SET reason=excluded.reason,
               recorded_at=excluded.recorded_at""",
            (job_id, reason or None, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.commit()

    def mark_seen(self, fingerprints: Iterable[str]) -> None:
        cur = self.conn.cursor()
        cur.executemany(
            "UPDATE jobs SET status = 'seen' WHERE fingerprint = ?",
            [(fp,) for fp in fingerprints],
        )
        self.conn.commit()
