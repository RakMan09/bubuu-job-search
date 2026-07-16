"""Command-line entry point for the automated job search."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import report
from .config import Config, load_config
from .models import Job
from .scoring import keep, score_job
from .sources import REGISTRY
from .storage import Store

log = logging.getLogger("jobsearch")


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def _fetch_all(config: Config) -> list[Job]:
    collected: list[Job] = []
    enabled = [name for name in REGISTRY if config.source_enabled(name)]
    total = len(enabled)
    for idx, name in enumerate(enabled, 1):
        log.info("[source %d/%d] Fetching from %s ...", idx, total, name)
        try:
            jobs = REGISTRY[name](config.search, config.source_config(name))
        except Exception as exc:
            log.warning("Source %s crashed: %s", name, exc)
            continue
        log.info("[source %d/%d] %s returned %d raw postings", idx, total, name, len(jobs))
        collected.extend(jobs)
    return collected


def _too_old(job: Job, max_age_days: int) -> bool:
    if max_age_days <= 0 or job.posted_at is None:
        return False
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    posted = job.posted_at
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    return posted < cutoff


def _dedupe(jobs: list[Job]) -> list[Job]:
    best: dict[str, Job] = {}
    for job in jobs:
        fp = job.fingerprint
        if fp not in best or job.score > best[fp].score:
            best[fp] = job
    return list(best.values())


def cmd_run(config: Config, args: argparse.Namespace) -> int:
    raw = _fetch_all(config)
    log.info("Collected %d raw postings from all sources.", len(raw))

    scored: list[Job] = []
    for job in raw:
        if _too_old(job, config.search.max_age_days):
            continue
        score_job(job, config.search)
        if keep(job, config.search):
            scored.append(job)

    ranked = _dedupe(scored)

    # Auto-feedback: drop roles previously marked "not interested" (by anyone,
    # on the dashboard) so they never resurface. Reads the shared decision store.
    if config.raw.get("suppress_not_interested", True):
        out_dir_early = Path(config.output.get("dir", "output"))
        db_early = Path(config.output.get("db", out_dir_early / "jobs.db"))
        try:
            from .decisions import open_decision_store

            with open_decision_store(db_early) as ds:
                suppressed = ds.get_suppressed_ids()
        except Exception as exc:
            log.warning("Could not load not-interested feedback: %s", exc)
            suppressed = set()
        if suppressed:
            before = len(ranked)
            ranked = [j for j in ranked if j.fingerprint not in suppressed]
            if before - len(ranked):
                log.info("Suppressed %d previously not-interested role(s).", before - len(ranked))

    ranked.sort(key=lambda j: (j.score, j.posted_at or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    log.info("%d postings matched and passed the score threshold.", len(ranked))

    verify_enabled = config.raw.get("verify_links", True) and not args.no_verify_links
    if verify_enabled and ranked:
        from . import verify

        log.info("Verifying %d application links ...", len(ranked))
        verify.verify_links(ranked)
        before = len(ranked)
        ranked = [j for j in ranked if j.link_ok is not False]
        dropped = before - len(ranked)
        if dropped:
            log.info("Dropped %d dead/expired links.", dropped)

    out_dir = Path(config.output.get("dir", "output"))
    db_path = Path(config.output.get("db", out_dir / "jobs.db"))
    with Store(db_path) as store:
        new_count, seen_count = store.upsert(ranked)
    log.info("Stored: %d new, %d already seen.", new_count, seen_count)

    formats = config.output.get("formats", ["csv", "json", "html"])
    if "csv" in formats:
        report.write_csv(ranked, out_dir / "jobs.csv")
    if "json" in formats:
        report.write_json(ranked, out_dir / "jobs.json")
    if "html" in formats:
        report.write_html(ranked, out_dir / "jobs.html", config.profile)

    # --publish copies the results to the tracked data file the hosted site
    # serves, so you can just `git add data/jobs.json && git commit && git push`.
    if getattr(args, "publish", False):
        publish_path = Path(config.raw.get("publish_path", "data/jobs.json"))
        publish_path.parent.mkdir(parents=True, exist_ok=True)
        report.write_json(ranked, publish_path)
        log.info("Published %d jobs to %s (commit & push to update the site).", len(ranked), publish_path)
    log.info("Reports written to %s/", out_dir)

    if not args.no_notify:
        from . import notify

        notify.dispatch(ranked, config.notify)

    print(f"\nDone. {len(ranked)} matches ({new_count} new). See {out_dir}/jobs.html")
    _print_top(ranked, limit=args.top)
    return 0


def cmd_list_sources(config: Config, args: argparse.Namespace) -> int:
    print("Available sources (enabled ✓ / disabled ✗):")
    for name in REGISTRY:
        mark = "✓" if config.source_enabled(name) else "✗"
        print(f"  {mark} {name}")
    return 0


def cmd_report(config: Config, args: argparse.Namespace) -> int:
    out_dir = Path(config.output.get("dir", "output"))
    db_path = Path(config.output.get("db", out_dir / "jobs.db"))
    with Store(db_path) as store:
        rows = store.query(min_score=args.min_score, only_new=args.only_new, limit=args.top)
    for r in rows:
        print(f"[{r['score']}] {r['title']} — {r['company']} ({r['location'] or 'n/a'})")
        print(f"        {r['url']}")
    print(f"\n{len(rows)} stored jobs shown.")
    return 0


def _print_top(jobs: list[Job], limit: int = 15) -> None:
    if not jobs:
        return
    print(f"\nTop {min(limit, len(jobs))} matches:")
    for job in jobs[:limit]:
        loc = job.location or ("Remote" if job.remote else "n/a")
        posted = job.posted_at.date().isoformat() if job.posted_at else "date n/a"
        print(f"  [{job.score:>3}/100 {job.match_level:<6}] {job.title} — {job.company} ({loc}) · {posted} [{job.source}]")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobsearch", description="Automated multi-source job search.")
    parser.add_argument("-c", "--config", default="config.yaml", help="Path to config YAML.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose logging.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Fetch, score, store, and report jobs.")
    p_run.add_argument("--no-notify", action="store_true", help="Skip notifications.")
    p_run.add_argument("--no-verify-links", action="store_true", help="Skip link verification.")
    p_run.add_argument("--publish", action="store_true", help="Also write data/jobs.json for the hosted site.")
    p_run.add_argument("--top", type=int, default=15, help="How many top matches to print.")
    p_run.set_defaults(func=cmd_run)

    p_src = sub.add_parser("list-sources", help="List sources and their enabled state.")
    p_src.set_defaults(func=cmd_list_sources)

    p_rep = sub.add_parser("report", help="Print stored jobs from the database.")
    p_rep.add_argument("--min-score", type=int, default=0)
    p_rep.add_argument("--only-new", action="store_true")
    p_rep.add_argument("--top", type=int, default=50)
    p_rep.set_defaults(func=cmd_report)

    p_serve = sub.add_parser("serve", help="Serve the interactive dashboard (decisions saved server-side).")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    p_serve.set_defaults(func=cmd_serve)

    return parser


def cmd_serve(config: Config, args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        print("The web server needs extra deps. Install with:\n"
              "  pip install -r requirements-web.txt", file=sys.stderr)
        return 2
    # Let the server discover the same paths this config uses.
    os.environ.setdefault("JOBSEARCH_CONFIG", args.config)
    print(f"Serving dashboard on http://{args.host}:{args.port}  (Ctrl+C to stop)")
    uvicorn.run("jobsearch.server:app", host=args.host, port=args.port, log_level="info")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    from .nettrust import enable_system_trust

    enable_system_trust()  # play nice with corporate VPN/proxy TLS inspection
    try:
        config = load_config(args.config)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print("Copy config.example.yaml to config.yaml and edit it.", file=sys.stderr)
        return 2
    return args.func(config, args)


if __name__ == "__main__":
    raise SystemExit(main())
