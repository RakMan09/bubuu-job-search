"""Command-line entry point for the automated job search."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone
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


def _row_expired(row: dict, max_age_days: int) -> bool:
    if max_age_days <= 0:
        return False
    d = row.get("posted_at") or ""
    if not d:
        return False  # unknown date — don't drop
    try:
        posted = date.fromisoformat(str(d)[:10])
    except ValueError:
        return False
    return (date.today() - posted).days > max_age_days


def _merge_published(new_rows: list[dict], path: Path, max_age_days: int,
                     suppressed: set[str]) -> list[dict]:
    """Union new results with the currently-published file so a thin run never
    wipes richer earlier results. Drops expired and not-interested roles."""
    try:
        existing = json.loads(path.read_text())
    except (OSError, ValueError):
        existing = []
    if not isinstance(existing, list):
        existing = []
    by_fp: dict[str, dict] = {}
    for r in existing:
        if not isinstance(r, dict):
            continue
        fp = r.get("fingerprint")
        if not fp or fp in suppressed or _row_expired(r, max_age_days):
            continue
        by_fp[fp] = r
    for r in new_rows:  # fresh results win over the stored copy
        fp = r.get("fingerprint")
        if fp:
            by_fp[fp] = r
    merged = list(by_fp.values())
    merged.sort(key=lambda r: int(r.get("score") or 0), reverse=True)
    return merged


def _dedupe(jobs: list[Job]) -> list[Job]:
    best: dict[str, Job] = {}
    for job in jobs:
        fp = job.fingerprint
        if fp not in best or job.score > best[fp].score:
            best[fp] = job
    return list(best.values())


def cmd_run(config: Config, args: argparse.Namespace) -> int:
    if config.raw.get("hr"):
        from .tracker_settings import load as load_tracker_settings

        load_tracker_settings(config)

    raw = _fetch_all(config)
    log.info("Collected %d raw postings from all sources.", len(raw))

    if config.raw.get("hr"):
        from .employer_watch import collect as collect_employers
        from .hr import snapshot

        direct, watchlist = collect_employers(config)
        return 0 if snapshot(raw + direct, config, watchlist=watchlist) else 1

    scored: list[Job] = []
    for job in raw:
        try:
            if _too_old(job, config.search.max_age_days):
                continue
            score_job(job, config.search)
            if keep(job, config.search):
                scored.append(job)
        except Exception as exc:  # a single malformed posting must not stop the run
            log.warning("Skipping a posting due to scoring error: %s", exc)

    ranked = _dedupe(scored)

    # Auto-feedback: drop roles previously marked "not interested" (by anyone,
    # on the dashboard) so they never resurface. Reads the shared decision store.
    suppressed: set[str] = set()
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

    # Optional semantic (embeddings) re-ranking: reorder by closeness to profile.
    sem_cfg = config.raw.get("semantic", {})
    if sem_cfg.get("enabled") and sem_cfg.get("api_key") and not args.no_semantic and ranked:
        from . import semantic
        from .scoring import match_level as _match_level

        out_dir_sem = Path(config.output.get("dir", "output"))
        if semantic.semantic_rerank(ranked, config.profile, sem_cfg, out_dir_sem / "semantic_cache.json"):
            for j in ranked:
                j.match_level = _match_level(j.score)
            ranked.sort(key=lambda j: (j.score, j.posted_at or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
            log.info("Re-ranked by semantic similarity to your profile.")

    # Optional AI re-ranking: judge the filtered candidates against the profile.
    ai_cfg = config.raw.get("ai", {})
    if ai_cfg.get("enabled") and ai_cfg.get("api_key") and not args.no_ai and ranked:
        from . import ai

        out_dir_ai = Path(config.output.get("dir", "output"))
        ran = ai.ai_rank(ranked, config.profile, ai_cfg, out_dir_ai / "ai_cache.json")
        if ran:
            before = len(ranked)
            drop_low = ai_cfg.get("drop_low_fit", True)
            kept = []
            for j in ranked:
                if not j.ai_relevant:
                    continue
                if drop_low and j.ai_fit.lower() == "low":
                    continue
                # Let the AI verdict drive the displayed level + rationale.
                if j.ai_fit:
                    j.match_level = j.ai_fit
                if j.ai_reason:
                    j.rationale = j.ai_reason
                kept.append(j)
            log.info("AI ranking kept %d of %d candidates.", len(kept), before)
            ranked = kept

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

    # --publish writes the tracked data file the hosted site serves. By default
    # it MERGES with the existing file (union by fingerprint, dropping expired
    # and not-interested roles) so a thin run (e.g. the API-only CI refresh)
    # never wipes richer results from a local JobSpy run. Use --replace to overwrite.
    if getattr(args, "publish", False):
        publish_path = Path(config.raw.get("publish_path", "data/jobs.json"))
        publish_path.parent.mkdir(parents=True, exist_ok=True)
        rows = [j.to_row() for j in ranked]
        if not getattr(args, "replace", False):
            rows = _merge_published(rows, publish_path, config.search.max_age_days, suppressed)
        publish_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("Published %d jobs to %s (commit & push to update the site).", len(rows), publish_path)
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


# env var(s) each key-based source needs
_SOURCE_KEYS = {
    "adzuna": ["ADZUNA_APP_ID", "ADZUNA_APP_KEY"],
    "jsearch": ["JSEARCH_API_KEY", "RAPIDAPI_KEY"],
    "jooble": ["JOOBLE_API_KEY"],
    "careerjet": ["CAREERJET_AFFID"],
}


def _source_readiness(name: str, scfg: dict) -> tuple[bool, str]:
    keyless = {"remoteok", "remotive", "arbeitnow", "jobicy", "himalayas", "themuse"}
    if name in keyless:
        return True, "keyless — ready"
    if name == "adzuna":
        ok = bool(scfg.get("app_id")) and bool(scfg.get("app_key"))
        return ok, "keys set" if ok else "MISSING ADZUNA_APP_ID / ADZUNA_APP_KEY"
    if name == "jsearch":
        ok = bool(scfg.get("api_key") or scfg.get("direct_api_key"))
        return ok, "key set" if ok else "MISSING JSEARCH_API_KEY or RAPIDAPI_KEY"
    if name == "jooble":
        ok = bool(scfg.get("api_key"))
        return ok, "key set" if ok else "MISSING JOOBLE_API_KEY"
    if name == "careerjet":
        ok = bool(scfg.get("affid"))
        return ok, "affid set" if ok else "MISSING CAREERJET_AFFID"
    if name in ("greenhouse",):
        n = len(scfg.get("boards", []) or [])
        return n > 0, f"{n} board(s)" if n else "no boards configured"
    if name in ("lever", "smartrecruiters", "recruitee"):
        n = len(scfg.get("companies", []) or [])
        return n > 0, f"{n} company(ies)" if n else "no companies configured"
    if name == "workable":
        n = len(scfg.get("accounts", []) or [])
        return n > 0, f"{n} account(s)" if n else "no accounts configured"
    if name == "rss":
        n = len(scfg.get("feeds", []) or [])
        return n > 0, f"{n} feed(s)" if n else "no feeds configured"
    if name == "ashby":
        n = len(scfg.get("orgs", []) or [])
        return n > 0, f"{n} org(s)" if n else "no orgs configured"
    if name == "jobspy":
        try:
            import jobspy  # noqa: F401

            return True, "python-jobspy installed"
        except ImportError:
            return False, "run: pip install python-jobspy"
    return True, ""


def cmd_status(config: Config, args: argparse.Namespace) -> int:
    print("Source readiness (● ready / ○ will be skipped):\n")
    for name in REGISTRY:
        enabled = config.source_enabled(name)
        ready, note = _source_readiness(name, config.source_config(name))
        if not enabled:
            print(f"  ○ {name:<16} disabled in config")
            continue
        dot = "●" if ready else "○"
        print(f"  {dot} {name:<16} {note}")

    # Env keys to set — only for enabled sources that aren't ready yet.
    missing: list[str] = []
    for name, envs in _SOURCE_KEYS.items():
        if not config.source_enabled(name):
            continue
        ready, _ = _source_readiness(name, config.source_config(name))
        if ready:
            continue  # credentials are already configured
        for env in envs:
            if not os.environ.get(env):
                missing.append(f"{env}  (for {name})")

    print("\nAPI keys:")
    if missing:
        print("  Set these to unlock more sources:")
        for env in dict.fromkeys(missing):
            print(f"    - {env}")
    else:
        print("  All enabled sources are ready.")

    turso = [e for e in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN") if not os.environ.get(e)]
    if turso:
        print("  Durable cloud decisions (optional) not set: " + ", ".join(turso))
    else:
        print("  Turso (durable decisions): configured.")

    ai_cfg = config.raw.get("ai", {})
    if ai_cfg.get("enabled"):
        if ai_cfg.get("api_key"):
            print(f"  AI re-ranking: ready (model {ai_cfg.get('model', 'gpt-4o-mini')}).")
        else:
            print("  AI re-ranking: enabled but OPENAI_API_KEY is empty.")
    else:
        print("  AI re-ranking: disabled.")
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

    p_run = sub.add_parser("run", help="Fetch and rank jobs using the selected profile.")
    p_run.add_argument("--no-notify", action="store_true", help="Skip notifications.")
    p_run.add_argument("--no-verify-links", action="store_true", help="Skip link verification.")
    p_run.add_argument("--no-ai", action="store_true", help="Skip AI re-ranking even if configured.")
    p_run.add_argument("--no-semantic", action="store_true", help="Skip semantic re-ranking even if configured.")
    p_run.add_argument("--publish", action="store_true", help="Also write data/jobs.json for the hosted site (merges by default).")
    p_run.add_argument("--replace", action="store_true", help="With --publish, overwrite instead of merging.")
    p_run.add_argument("--top", type=int, default=15, help="How many top matches to print.")
    p_run.set_defaults(func=cmd_run)

    p_src = sub.add_parser("list-sources", help="List sources and their enabled state.")
    p_src.set_defaults(func=cmd_list_sources)

    p_status = sub.add_parser("status", help="Show source readiness and which API keys are empty.")
    p_status.set_defaults(func=cmd_status)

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
