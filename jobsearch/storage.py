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
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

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

    def mark_seen(self, fingerprints: Iterable[str]) -> None:
        cur = self.conn.cursor()
        cur.executemany(
            "UPDATE jobs SET status = 'seen' WHERE fingerprint = ?",
            [(fp,) for fp in fingerprints],
        )
        self.conn.commit()
