"""Compare configured aggregators using the same small set of searches."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .cli import _source_readiness, _too_old
from .config import load_config
from .hr import evaluate, identity
from .nettrust import enable_system_trust
from .sources import REGISTRY

PROVIDERS = ["careerjet", "jsearch", "jooble", "adzuna"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-c", "--config", default="config.yaml")
    parser.add_argument("--providers", nargs="+", choices=PROVIDERS, default=PROVIDERS)
    parser.add_argument("--locations", nargs="+", default=["Delhi", "Gurgaon", "Noida"])
    parser.add_argument("--queries", nargs="+", default=["HR Recruiter", "EAP Counsellor", "Talent Acquisition Associate"])
    args = parser.parse_args()
    enable_system_trust()
    cfg = load_config(args.config)
    path = Path(cfg.raw["hr"]["snapshot"])
    baseline = json.loads(path.read_text())["jobs"] if path.exists() else []
    existing = {identity(job) for job in baseline}
    output = []
    for provider in args.providers:
        options = {**cfg.source_config(provider), "locations": args.locations, "wheres": args.locations,
                   "queries": args.queries, "pages": 1, "max_pages": 1, "num_pages": 1}
        ready, message = _source_readiness(provider, options)
        if not ready:
            output.append({"provider": provider, "status": message})
            continue
        raw = REGISTRY[provider](cfg.search, options)
        matches = {}
        for job in raw:
            if not _too_old(job, cfg.search.max_age_days) and (row := evaluate(job, cfg)):
                matches[identity(row)] = row
        output.append({
            "provider": provider,
            "status": "returned listings" if raw else "no listings returned",
            "raw": len(raw),
            "eligible_unique": len(matches),
            "new_vs_local_snapshot": len(matches.keys() - existing),
            "eligible_with_pay": sum(bool(row["pay"]) for row in matches.values()),
            "eligible_with_experience": sum(row["experience"] is not None for row in matches.values()),
        })
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
