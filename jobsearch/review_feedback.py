"""Save approved job-review examples for local extractor evaluation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

FIELDS = {"pay", "experience", "workweek", "expectations", "employment_type"}
DEFAULT_OUTPUT = Path("output/hr/review-feedback.json")


def examples(tracker: dict) -> list[dict]:
    result = []
    for key, job in sorted(tracker["jobs"].items()):
        record = job.get("review")
        if not record or record.get("status") != "verified":
            continue
        baseline = record.get("baseline", {})
        for field, item in sorted(record.get("changes", {}).items()):
            if field not in FIELDS or item["value"] == baseline.get(field):
                continue
            result.append({
                "job_id": key,
                "title": record["title"],
                "company": record["company"],
                "source": record["source"],
                "listing_url": record["url"],
                "field": field,
                "extracted": baseline.get(field),
                "reviewed": item["value"],
                "quote": item["quote"],
                "evidence_url": item["source_url"],
            })
    return result


def write(tracker: dict, path: Path = DEFAULT_OUTPUT) -> int:
    rows = examples(tracker)
    if not rows and not path.exists():
        return 0
    content = json.dumps({"version": 1, "examples": rows}, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return len(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        file.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return len(rows)
