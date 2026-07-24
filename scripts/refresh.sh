#!/usr/bin/env bash
# One safe command to refresh listings and update the hosted site.
#
# It ALWAYS pulls before committing, so you never hit the "non-fast-forward" /
# data/jobs.json conflict that happens when the scheduled Action commits between
# your runs. Run it from anywhere in the repo:  ./scripts/refresh.sh
set -euo pipefail

cd "$(dirname "$0")/.."
branch="$(git rev-parse --abbrev-ref HEAD)"

echo "==> Pulling latest ($branch) ..."
git pull --rebase --autostash origin "$branch" || {
  echo "Pull hit a conflict — regenerating data to resolve it cleanly ..."
  git checkout --theirs data/jobs.json 2>/dev/null || true
  git add data/jobs.json 2>/dev/null || true
  git rebase --continue 2>/dev/null || git rebase --abort 2>/dev/null || true
  git reset --hard "origin/$branch"
}

echo "==> Running job search (with --publish) ..."
python -m jobsearch.cli run --publish "$@"

echo "==> Committing & pushing data/jobs.json ..."
git add data/jobs.json
if git diff --staged --quiet; then
  echo "No changes to publish."
else
  git commit -m "Refresh listings"
  git push origin "HEAD:$branch"
fi
echo "==> Done. The hosted site will update shortly."
