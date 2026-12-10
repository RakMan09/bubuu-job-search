#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec "${JOBSEARCH_PYTHON:-.venv/bin/python}" scripts/hr_runner.py "$@"
