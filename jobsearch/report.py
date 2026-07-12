"""Output writers: CSV, JSON, and an HTML dashboard."""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .models import Job

CSV_FIELDS = [
    "score",
    "title",
    "company",
    "location",
    "source",
    "matched_clusters",
    "matched_keywords",
    "salary",
    "posted_at",
    "url",
]


def write_csv(jobs: Iterable[Job], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for job in jobs:
            row = job.to_row()
            writer.writerow({k: row.get(k, "") for k in CSV_FIELDS})


def write_json(jobs: Iterable[Job], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([j.to_row() for j in jobs], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def write_html(jobs: list[Job], path: Path, profile: dict | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    name = (profile or {}).get("name", "Job Search")
    rows = "\n".join(_row_html(j) for j in jobs)
    doc = _TEMPLATE.format(
        name=html.escape(str(name)),
        generated=generated,
        count=len(jobs),
        rows=rows or _EMPTY_ROW,
    )
    path.write_text(doc, encoding="utf-8")


def _row_html(job: Job) -> str:
    clusters = "".join(
        f'<span class="chip">{html.escape(c)}</span>' for c in job.matched_clusters
    )
    posted = job.posted_at.strftime("%Y-%m-%d") if job.posted_at else "—"
    remote = "Remote" if job.remote else ""
    loc = html.escape(job.location or "—")
    if remote and "remote" not in loc.lower():
        loc = f"{loc} · {remote}"
    return f"""
    <tr>
      <td class="score">{job.score}</td>
      <td>
        <a href="{html.escape(job.url)}" target="_blank" rel="noopener">{html.escape(job.title)}</a>
        <div class="clusters">{clusters}</div>
      </td>
      <td>{html.escape(job.company or '—')}</td>
      <td>{loc}</td>
      <td class="src">{html.escape(job.source)}</td>
      <td>{html.escape(job.salary or '—')}</td>
      <td>{posted}</td>
    </tr>"""


_EMPTY_ROW = '<tr><td colspan="7" style="text-align:center;padding:2rem">No matching jobs found this run.</td></tr>'

_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} — Job Matches</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
         margin: 0; padding: 0 1rem 3rem; background:#f7f7f9; color:#1a1a1a; }}
  header {{ padding: 1.5rem 0 1rem; }}
  h1 {{ margin: 0 0 .25rem; font-size: 1.4rem; }}
  .meta {{ color:#666; font-size:.9rem; }}
  table {{ width:100%; border-collapse: collapse; background:#fff; border-radius:10px;
          overflow:hidden; box-shadow: 0 1px 4px rgba(0,0,0,.08); }}
  th, td {{ text-align:left; padding:.7rem .8rem; border-bottom:1px solid #eee; vertical-align:top; }}
  th {{ background:#22223b; color:#fff; position:sticky; top:0; font-size:.8rem;
       text-transform:uppercase; letter-spacing:.03em; }}
  tr:hover td {{ background:#fafaff; }}
  td.score {{ font-weight:700; color:#0a7d34; font-variant-numeric: tabular-nums; }}
  td.src {{ font-size:.8rem; color:#555; }}
  a {{ color:#2b4eff; text-decoration:none; font-weight:600; }}
  a:hover {{ text-decoration:underline; }}
  .clusters {{ margin-top:.35rem; }}
  .chip {{ display:inline-block; background:#eef0ff; color:#3340b0; font-size:.7rem;
          padding:.1rem .5rem; border-radius:99px; margin:.1rem .2rem .1rem 0; }}
</style>
</head>
<body>
  <header>
    <h1>{name} — Job Matches</h1>
    <div class="meta">{count} ranked openings · generated {generated}</div>
  </header>
  <table>
    <thead>
      <tr><th>Score</th><th>Role</th><th>Company</th><th>Location</th><th>Source</th><th>Salary</th><th>Posted</th></tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>
</body>
</html>"""
