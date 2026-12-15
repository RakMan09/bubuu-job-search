#!/usr/bin/env python3
"""Run the HR search locally and publish just the static site to GitHub Pages."""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jobsearch.config import Config

ROOT = Path(__file__).resolve().parent.parent
PAGES_REMOTE = "https://github.com/RakMan09/bubuu-job-search.git"
PAGES_AUTHOR = "Delhi NCR HR Jobs"
PAGES_EMAIL = "73652360+RakMan09@users.noreply.github.com"
log = logging.getLogger("hr_runner")


def build(snapshot: Path, destination: Path, config: Config | None = None) -> None:
    data = json.loads(snapshot.read_text()) if snapshot.exists() else {
        "updated_at": None,
        "minimum_take_home": 35000,
        "six_day_minimum_take_home": 50000,
        "sources": {},
        "jobs": [],
    }
    if not isinstance(data.get("jobs"), list):
        raise ValueError("The job snapshot is invalid.")
    from jobsearch.config import load_config
    from jobsearch.hr import normalize_feed

    data = normalize_feed(data, config or load_config(ROOT / "config.yaml"))
    destination.mkdir(parents=True, exist_ok=True)
    for asset in sorted((ROOT / "site").iterdir()):
        if asset.is_file():
            shutil.copyfile(asset, destination / asset.name)
    (destination / "jobs.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    (destination / ".nojekyll").touch()


def publish(snapshot: Path, remote: str, config: Config | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="hr-pages-") as temp:
        repo = Path(temp)

        def git(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
            return subprocess.run(
                ["git", "-C", str(repo), *args], check=check, text=True, capture_output=capture,
            )

        git("init", "-q", "-b", "gh-pages")
        branch = git("ls-remote", "--exit-code", "--heads", remote, "gh-pages", check=False)
        if branch.returncode == 0:
            git("fetch", "-q", "--depth=1", remote, "refs/heads/gh-pages")
            git("reset", "-q", "--hard", "FETCH_HEAD")
        elif branch.returncode != 2:
            branch.check_returncode()
        build(snapshot, repo, config)
        git("add", "--", ".nojekyll", "index.html", "style.css", "app.js", "tracker.js", "tracker-sync.js", "review.js", "jobs.json")
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            log.info("The published site is already up to date.")
            return
        git("-c", f"user.name={PAGES_AUTHOR}", "-c", f"user.email={PAGES_EMAIL}",
            "commit", "-qm", "Refresh Delhi NCR HR jobs")
        git("push", remote, "HEAD:refs/heads/gh-pages")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=3, help="Hours between scan starts (default 3).")
    parser.add_argument("--once", action="store_true", help="Run one scan and exit.")
    parser.add_argument("--remote", help="Git URL to publish to, or set HR_PAGES_REMOTE.")
    parser.add_argument("--local", action="store_true", help="Run without pushing to GitHub.")
    parser.add_argument("--preview", action="store_true", help="Only write output/hr/site for local serving.")
    parser.add_argument("--publish-existing", action="store_true", help="Publish the current snapshot without scanning.")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    args = parser.parse_args()
    if not 0 < args.hours < float("inf"):
        parser.error("--hours must be a positive, finite number")
    if args.publish_existing and (args.preview or args.local):
        parser.error("--publish-existing cannot be combined with --preview or --local")
    if args.remote and args.local:
        parser.error("choose --remote or --local")
    remote = None if args.local else args.remote or os.environ.get("HR_PAGES_REMOTE") or PAGES_REMOTE
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.chdir(ROOT)
    from jobsearch.config import load_config

    config = load_config(args.config)
    snapshot = Path(config.raw["hr"]["snapshot"])
    if args.preview:
        build(snapshot, ROOT / "output/hr/site", config)
        return 0

    lock_dir = ROOT / "output/hr"
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / "runner.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log.error("The HR runner is already active in this checkout.")
            return 1
        while True:
            start = time.monotonic()
            try:
                if not args.publish_existing:
                    subprocess.run(
                        [sys.executable, "-m", "jobsearch.cli", "-c", str(args.config), "run"],
                        check=True, timeout=90 * 60,
                    )
                if remote:
                    publish(snapshot, remote, config)
                else:
                    build(snapshot, lock_dir / "site", config)
                    log.info("Local site refreshed at output/hr/site.")
                status = 0
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                log.error("Refresh failed: %s", exc)
                status = 1
            if args.once or args.publish_existing:
                return status
            delay = max(60, args.hours * 3600 - (time.monotonic() - start))
            log.info("Next scan in %.0f minutes. Press Ctrl+C to stop.", delay / 60)
            time.sleep(delay)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        log.info("HR search stopped.")
        raise SystemExit(130)
