# Automated Job Search

A configurable, multi-source job aggregator that searches many portals at once,
scores each posting against your target roles, de-duplicates across sites, stores
results in a local database, and produces a ranked HTML/CSV/JSON report. It can
also email/Slack you a digest of new matches.

It was set up for a **Counselling Psychologist targeting mental-health,
corporate-wellness, and sexual-health roles in Bangalore**, but everything is
driven by `config.yaml`, so it works for any role in any location.

## How it finds jobs

The tool pulls from three tiers of sources:

| Tier | Sources | Needs | Notes |
|------|---------|-------|-------|
| **Keyless APIs** | RemoteOK, Remotive, Arbeitnow, Jobicy | nothing | Global remote roles; work out of the box |
| **Free-key API** | Adzuna (India) | free API key | Best for Bangalore/India listings |
| **Company ATS boards** | Greenhouse, Lever, Ashby | company tokens | Target specific employers directly |
| **Big-portal aggregator** | LinkedIn, Indeed, Naukri, Google, Glassdoor via [JobSpy](https://github.com/speedyapply/JobSpy) | `pip install python-jobspy` | Highest coverage for India; see ToS note below |

Every posting is scored by keyword **clusters** (clinical / corporate wellness /
sexual health / training), with title matches weighted higher than description
matches, plus a location/remote filter. Only jobs that match a cluster, pass the
location filter, and clear the `min_score` threshold are kept.

## Quick start

```bash
pip install -r requirements.txt

# Optional but recommended for India coverage (LinkedIn/Indeed/Naukri/Google):
pip install python-jobspy

# The repo ships a ready-to-use config.yaml. Run it:
python -m jobsearch.cli -c config.yaml run
```

Open `output/jobs.html` for a ranked dashboard. Results are also in
`output/jobs.csv`, `output/jobs.json`, and the de-dup database `output/jobs.db`.

### Useful commands

```bash
python -m jobsearch.cli list-sources          # show which sources are enabled
python -m jobsearch.cli run --top 30           # print top 30 to the console
python -m jobsearch.cli report --only-new      # list only newly-seen jobs from the DB
python -m jobsearch.cli -v run                 # verbose logging
```

## Configuration

Edit `config.yaml` (a documented template is in `config.example.yaml`).

- **`search.keyword_clusters`** — your target titles, grouped. Add/remove freely.
- **`search.locations`** / **`remote_ok`** — where you'll work. `"KA"` is included
  because Indeed India returns Karnataka as `KA, IN`.
- **`search.min_score` / `max_age_days`** — how strict, and how fresh.
- **`sources.*.enabled`** — turn each source on/off.

### Credentials (kept out of the file)

Values written as `${VAR}` are read from the environment:

```bash
export ADZUNA_APP_ID=xxxx          # free at https://developer.adzuna.com
export ADZUNA_APP_KEY=xxxx
# optional notifications:
export SMTP_HOST=... SMTP_USER=... SMTP_PASSWORD=... NOTIFY_EMAIL=you@example.com
export SLACK_WEBHOOK_URL=https://hooks.slack.com/...
```

### Targeting specific employers (Greenhouse / Lever / Ashby)

Many wellness/therapy startups host careers pages on these ATSs. Add the token
from the board URL, e.g. `boards.greenhouse.io/<token>` → put `<token>` under
`sources.greenhouse.boards`. Unknown/incorrect tokens are skipped silently.

## Automating it (fully hands-off)

Run it on a schedule; the SQLite DB remembers what you've already seen, so you
only get alerted about genuinely new roles.

**cron (daily at 8am):**

```
0 8 * * * cd /path/to/repo && /usr/bin/python3 -m jobsearch.cli -c config.yaml run >> output/cron.log 2>&1
```

Enable `notify.email` or `notify.slack` in `config.yaml` to get a digest of new
matches each run. This is a ToS-safe way to be *notified*; keep **applying**
manual and tailored — auto-apply tools hurt you for counselling roles.

## A note on scraping / Terms of Service

The keyless APIs, Adzuna, and the ATS boards are official, sanctioned endpoints.
LinkedIn, Indeed, Naukri, and Glassdoor do **not** offer open APIs and their
terms prohibit scraping. The `jobspy` source relies on the third-party
`python-jobspy` package to read those portals; enabling it is at your discretion
and risk. It is skipped gracefully if the package isn't installed.

## Development

```bash
pip install pytest
python -m pytest -q
```

## Project layout

```
jobsearch/
  cli.py            # entry point: run / list-sources / report
  config.py         # YAML loading + ${ENV} expansion
  models.py         # Job dataclass + de-dup fingerprint
  scoring.py        # keyword-cluster scoring + location filter
  storage.py        # SQLite store (cross-run de-dup)
  report.py         # CSV / JSON / HTML dashboard
  notify.py         # email + Slack digests
  sources/          # one module per portal
tests/              # unit + integration tests
config.yaml         # your live configuration
config.example.yaml # documented template
```
