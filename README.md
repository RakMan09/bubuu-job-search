# Delhi NCR & Remote Job Search

The primary profile searches the 20 HR, recruiting, people operations, EAP and learning and development titles in [config.yaml](config.yaml), with related titles mapped to the same role. The dashboard separates Delhi, Noida, Gurgaon, Nearby NCR, Remote and Location Unspecified. Remote searches include India-wide queries. Explicitly out-of-area on-site roles and remote roles restricted to a foreign market are excluded. The search looks back seven days when a posting date is available.

[Open the public dashboard](https://rakman09.github.io/bubuu-job-search/)

## Run on your Mac

From this repository:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-hr.txt
gh auth login
gh auth setup-git
```

Run once and publish, or start the recurring search:

```bash
./scripts/refresh.sh --once
./scripts/refresh.sh --hours 3
```

Run either command on its own. The recurring command starts immediately and normally starts the next scan three hours later. Use `--hours 2` for every two hours. Keep the terminal open and the Mac awake. Press **Ctrl+C** to stop. The public site continues to serve its last published snapshot. If a scan fails or gets zero raw postings it preserves the previous snapshot; the recurring runner retries on its next cycle.

Run locally without pushing and preview the dashboard:

```bash
./scripts/refresh.sh --once --local
.venv/bin/python -m http.server 8765 --bind 127.0.0.1 --directory output/hr/site
```

Open [the local preview](http://127.0.0.1:8765). To rebuild the preview from your most recent local snapshot without another scan, run `./scripts/refresh.sh --preview`.

## Private tracker and LinkedIn saved posts

The public dashboard has Jobs, Review, Saved posts, Follow-ups, and Settings tabs. **Jobs** includes collapsible role families, a status filter, notes, and optional reasons for skipping roles. **Saved posts** is an outreach list. **Follow-ups** schedules reminders from a date and time and highlights today's and overdue items on the dashboard. Mark each reminder done to advance its schedule. **Settings** saves the search titles, pay thresholds, and job-edit sync interval.

1. Create a [fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new) restricted to the private repository `RakMan09/bubuu-job-tracker-data`. Under repository permissions, choose **Contents: Read and write**.
2. In [dashboard Settings](https://rakman09.github.io/bubuu-job-search/#settings), paste the token and select **Connect**. Repeat in each browser session where you want to access the private tracker. Job edits sync in batches every 15 minutes by default while connected. Use **Sync now** before closing the browser to push pending job edits immediately. Unsent edits stay queued on that device. Settings, post removals, and follow-up edits sync immediately while connected.
3. On the LinkedIn computer, download and extract the [updated post-hider extension](https://github.com/RakMan09/bubuu-job-tracker-data/blob/main/extensions/linkedin-post-hider-tracker.zip). Keep the existing unpacked extension path to preserve its local filters, then reload it in Chrome's extensions page. Open the extension popup, expand **Private saved posts**, connect using the same private repo permissions, and select **Save to tracker** on a LinkedIn post. Only the shareable URL, visible author/link, company if available, and up to 800 characters of visible text are saved.
4. On the search Mac, sign in to `gh` with access to the private repo or set `JOB_TRACKER_READ_TOKEN` to a token with **Contents: Read** for that repo. The runner loads saved search titles and pay settings at the beginning of each scan. If GitHub is unavailable, it uses the local configuration. Leave Jooble and Adzuna credentials in the runner's terminal environment.

Private records go directly to the private tracker repository, including when the search Mac is off. Connected dashboard tabs load the latest private data on open or return to focus. The extension uses a Chrome service worker, keeps only unsent posts locally, and retries queued posts while connected. Tokens stay in the browser or extension session. Follow-up reminders appear in the open dashboard and use the browser's local time. Git history in the private repository retains prior versions. Structured skip reasons lower the match score of similar jobs within the role family. The adjusted score breaks ties in posting time. An optional free-text reason applies only to the same employer and role.

## Review extracted job details

1. Open **Review**. The queue includes every unreviewed listing, even when the local extraction appears complete. Missing or questionable fields are highlighted. You can also send any job to this queue with **Review** on its listing.
2. Download `job-review.json` with the entire review queue, or deselect individual listings first. Attach it in ChatGPT and use **Copy review prompt**. The packet includes listing links, original extracted fields, and saved source excerpts. For blocked pages, paste the relevant job-description text directly into the review chat if you have access to it.
3. Download the returned `job-review-results.json` and import it in **Review**. The dashboard validates listing IDs, supported fields, and evidence URLs, then applies verified results immediately. Returned corrections take precedence over local extraction. The import accepts fractional workweeks and labels alternate HTTPS evidence links as ChatGPT citations. Valid corrections apply even when another field is malformed. The queue shows which fields still need attention, and inaccessible listings stay queued.

Imported corrections update the connected dashboard's pay, experience, workweek, responsibilities, employment type, and relevant match scores. Listings found to exceed a screening criterion remain visible with a warning so you can see the change. Review data syncs through the private tracker repository. The public feed serves the original extraction. The next search run saves imported before-and-after evidence in `output/hr/review-feedback.json` for testing extractor improvements. The review does not automatically rewrite extraction rules.

## How listings are ranked

| Factor | Maximum | How it works |
| --- | ---: | --- |
| Pay | 40 | ₹40,000 per month is the target. Scores rise with pay, with smaller gains at higher amounts. The score uses the lower end of a stated range and discounts advertised pay or an upper bound with no stated minimum. Missing pay earns zero. |
| Workweek | 25 | Five days earns 25, four days 22, unknown or variable days 8, and six days 5. |
| Experience | 20 | A one-year candidate gets full points when the stated requirement fits. Roles requiring closer to two years and those with unspecified experience get fewer points. |
| Location | 15 | Remote earns 15, Delhi 12, Gurgaon 9, Noida 6, Nearby NCR 3, and an unspecified location zero. |

- The search excludes titles containing **Senior** or **Sr.**, stated take-home at or below ₹35,000, and advertised ranges capped at ₹35,000 or less. Six-day roles require at least ₹50,000 in stated take-home.
- Experience minimums above two years and ranges starting at two and extending higher are excluded. A range such as 1–3 years remains eligible. The search also excludes an explicit requirement for HR or recruiting experience when the posting gives no indication that psychology or related experience is accepted.
- Expand a listing’s score to see the breakdown. Turn on **Group by role family** to view collapsible families with each family sorted independently. The pay sliders match listings whose stated range overlaps the selected interval.

## Posting dates and times

Listings open in **Newest posted** order across all families. The site shows a source-reported posting date and, when the source supplies a clock time and timezone, converts it to IST. Exact timestamps sort before date-only entries on the same calendar day. Match score breaks ties, including among undated jobs at the bottom. JobSpy may supply only a date, and dates derived from relative age on Glassdoor or Google are approximate. Adzuna and Lever creation dates are marked as estimates. Jooble's last-update timestamp, the scan time, and the time a listing was first observed are excluded from the posting date.

Listing labels update from today's calendar date in India. The exact date and available time appear when you hover over the label. Under **Posted**, use the day slider to choose today, yesterday, or a specific day up to 30 days ago. The hour slider covers the last 1–72 hours and uses source clock times. Clear the filter with **Any time** to include listings with no posting date.

## Source coverage

The direct-board adapter searches LinkedIn, Indeed, Naukri, Google Jobs and Glassdoor. Optional API access uses `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`, `RAPIDAPI_KEY` for JSearch, `JOOBLE_API_KEY`, or `CAREERJET_AFFID`. Set them in the terminal environment when available. RSS/Atom feeds can be added in `config.yaml`. Sources can rate-limit or omit fields, and some require permission or an API subscription. Use each source through access that permits automated retrieval and publication.

The runner requests up to 20 LinkedIn results per search and uses LinkedIn's remote filter on the India-wide remote queries. Naukri uses a smaller set of search terms, requests up to six results per search, and skips individual detail requests. If either board reports restricted access, it pauses for the rest of the scan while the other sources continue. The run log shows unique raw counts by board.

For duplicate openings, verified employer feeds have first choice of link, followed by LinkedIn. The dashboard can still retain stronger pay or other evidence from another copy. Use the **Source** filter to see LinkedIn listings only. LinkedIn's documented Job Posting API is for authorized partners publishing jobs. For more first-party coverage, use [LinkedIn job alerts](https://www.linkedin.com/help/linkedin/answer/a511279) for each combination of role family and location.

### Employer watchlist

Open **Employer watchlist** on the dashboard to see the automatic feeds and manual career links. Automatic entries in `config.yaml` identify the provider and the exact employer board. The feeds include Lyra Health, Intellect, Paytm, Paytm Payments Services, Cielo, and Allegis Global Solutions. Cielo and Allegis use the public SmartRecruiters API, filtered to India. Their shortlisted posting details use the same request budget as the rest of the watchlist. The runner reads them on each scan and considers eligible roles posted within 30 days. Under **Staffing**, Randstad India, Adecco India, TeamLease, CIEL HR, and Quess link to their official job boards. Randstad India requires written permission for storing or republishing its site data, so its HR board is a direct link. Staffing firms may list jobs for clients, and the named agency may be the recruiter rather than the hiring company. Use **Watchlist feeds only** to filter the listings.

For shortlisted official postings, the runner reads [JobPosting metadata](https://developers.google.com/search/docs/appearance/structured-data/job-posting) where available, with a 12-detail-request budget per scan. It caches selected fields locally in SQLite for 24 hours, or six hours for a lookup without structured data. **Job details and evidence** shows the available evidence, its type, and a link to the original source. When an employer and another board list the same opening, the dashboard prefers the employer link and can retain stronger pay evidence or complementary details from the other source.

### Compare aggregators

Jooble and Adzuna run on every normal refresh when `JOOBLE_API_KEY`, `ADZUNA_APP_ID`, and `ADZUNA_APP_KEY` are exported in the Terminal that starts the runner. If the runner is already open, stop it with **Ctrl+C** and restart it from that Terminal. The public dashboard includes a linked Adzuna attribution on each listing that uses its data.

JSearch is paused in the main search configuration. Its pilot still accepts an OpenWeb Ninja key in `JSEARCH_API_KEY` or a RapidAPI key in `RAPIDAPI_KEY` when explicitly selected. Keep credentials in the local environment.

```bash
.venv/bin/python -m jobsearch.aggregator_pilot --locations Delhi Gurgaon Noida --queries 'HR Recruiter' 'EAP Counsellor' 'Talent Acquisition Associate'
```

This small pilot uses the same queries for each provider and reports raw results, eligible unique listings, overlap with the local snapshot, and availability of pay or experience. Check each provider’s terms and quota before enabling a larger schedule. [Careerjet](https://www.careerjet.co.in/partners/api) · [JSearch](https://www.openwebninja.com/api/jsearch) · [Jooble](https://jooble.org/api/about) · [Adzuna](https://developer.adzuna.com/)

Only the static dashboard and public listing snapshot go to the `gh-pages` branch of [bubuu-job-search](https://github.com/RakMan09/bubuu-job-search). The default branch holds the source code. Override the publishing Git URL with `HR_PAGES_REMOTE` or `--remote`. For another Pages repository, select **Settings → Pages → Deploy from a branch → gh-pages → / (root)** after the first push.

## Previous counselling workflow

The previous profile is available with `python -m jobsearch.cli -c config.counselling.yaml run`. The workflow for the previous dashboard is manual. The remaining notes describe that legacy profile and server. Use `-c config.counselling.yaml` before the legacy subcommand in the examples below.

### Legacy search and server dashboard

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
| **Keyless APIs** | RemoteOK, Remotive, Arbeitnow, Jobicy, Himalayas, The Muse | nothing | Global remote + People/HR/L&D roles; work out of the box |
| **Free-key aggregators** | **Adzuna** (India), **JSearch** (Google-for-Jobs on RapidAPI), **Jooble**, **Careerjet** (India) | free API keys | Broadest India coverage; JSearch aggregates LinkedIn/Indeed/Glassdoor/ZipRecruiter/company boards |
| **Company ATS boards** | Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable | company tokens | Target specific employers directly |
| **Generic RSS/Atom feeds** | any NGO board, company feed, or job-alert RSS | feed URLs | ToS-safe way to add sites without an API |
| **Big-portal aggregator** | LinkedIn, Indeed, Google, Glassdoor via [JobSpy](https://github.com/speedyapply/JobSpy) | `pip install python-jobspy` | High India coverage; see ToS note below |

### AI re-ranking (optional)

After the keyword/rules filter narrows the pool, an optional AI step (OpenAI)
judges each remaining posting against your profile — dropping off-domain / low-fit
roles that keywords can't catch (e.g. edtech "academic counselor" sales jobs) and
writing a tailored "why it fits" line. It's cheap (runs only on the shortlist,
batched, and cached by fingerprint) and **fail-open** (an API error never drops
your list). Configure under `ai:` in `config.yaml` and set the key:

```bash
export OPENAI_API_KEY=sk-...      # never commit this
python -m jobsearch.cli run       # AI ranks the shortlist; --no-ai to skip
```

Default model is `gpt-4o-mini` (cheap); change `ai.model` if your account uses a
different one. Set `ai.enabled: false` to turn it off entirely.

**Semantic (embeddings) re-ranking** (`semantic:` in config) is a second optional
OpenAI-powered step that reorders the shortlist by *meaning*-similarity to your
target profile, so the closest fits float to the top even when the wording
differs. It's cheaper than the chat step, cached by fingerprint, and blends into
the score (`semantic.weight`). `--no-semantic` skips it.

**Company blocklist:** add employer-name substrings to `search.exclude_companies`
to always drop specific companies (staffing mills, edtechs, etc.).

### Which keys are empty? Run `status`

```bash
python -m jobsearch.cli status
```

It shows every source as ready (●) or skipped (○) and lists exactly which API
keys are unset. The biggest coverage wins are the two free aggregator keys:

| Env var | Source | Get it (free) |
|---|---|---|
| `RAPIDAPI_KEY` | JSearch (Google for Jobs) | https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch → Subscribe (Basic/free) → copy the key |
| `JOOBLE_API_KEY` | Jooble | https://jooble.org/api/about → request key (instant) |
| `CAREERJET_AFFID` | Careerjet (India) | https://www.careerjet.com/partners/api/ → get an affiliate id |

Set them before running (add to `~/.zshrc` to persist):

```bash
export RAPIDAPI_KEY=...
export JOOBLE_API_KEY=...
export CAREERJET_AFFID=...
python -m jobsearch.cli status      # confirm they now show ●
```

Every posting is scored by keyword **clusters** (clinical / corporate wellness /
sexual health / training), with title matches weighted higher than description
matches, plus a location/remote filter. Only jobs that match a cluster, pass the
location filter, and clear the `min_score` threshold are kept.

## How the score works

Each posting gets a **normalized 0–100 relevance score**, and results are sorted
**highest first** everywhere (console, HTML, CSV, JSON, and the DB). Points are
accumulated then clamped to 100:

| Signal | Points |
|---|---|
| Each target keyword found in the **title** | +22 (title total capped at 55) |
| All words of a multi-word keyword present in the title (partial) | +8 |
| Each extra keyword-**cluster** matched (breadth of fit) | +10 (capped at 20) |
| Each keyword found only in the **description / tags** | +4 (capped at 12) |
| Location matches a wanted location (Bangalore/Karnataka/India) | +30 |
| Generic remote role (allowed, not a wanted match) | +18 |
| A "negative hint" in the title (e.g. `software engineer`) | −40 each |
| A title on the `exclude_keywords` list | **dropped** |

Each job also gets a **Match Level** derived from the score — **High** (≥65),
**Medium** (45–64), or **Low** (<45) — and a one-line **rationale** explaining
why it's relevant (e.g. *"Corporate wellness / employee wellbeing role in
Bengaluru — aligns with a counselling-psychology background · posted 2d ago."*).
Recent postings get a scoring bonus (within 72h > within a week), so fresh roles
rise to the top. Rough reading of the 0–100 score:

- **80–100** — excellent, highly on-target (multiple keyword/cluster hits + right location)
- **50–79** — strong match
- **45–49** — worth a look
- **< 45** — filtered out (default `min_score`, quality-first)

For example, "Counselling Psychologist" in Bengaluru scores `22 + 30 ≈ 52`; an
"EAP Counsellor" (matching both the clinical and corporate clusters) in
Bengaluru scores `~44 title/breadth + 30 ≈ 74`. Tune `search.min_score` to trade
recall for precision.

### Remote roles from foreign markets

With `remote_ok: true`, genuinely global remote roles are kept, but "remote"
roles locked to a foreign market (e.g. *"Remote, United States"*, *"Remote -
Illinois"*) are **automatically dropped** — a built-in list of US states and
Western countries handles this, and you can extend it via
`search.remote_exclude_markers`.

## Quick start

```bash
pip install -r requirements.txt

# Optional but recommended for India coverage (LinkedIn/Indeed/Naukri/Google):
pip install python-jobspy

# The repo ships a ready-to-use config.yaml. Run it:
python -m jobsearch.cli -c config.yaml run
```

Open `output/jobs.html` for the interactive dashboard. Results are also in
`output/jobs.csv`, `output/jobs.json`, and the de-dup database `output/jobs.db`.

### The dashboard (`output/jobs.html`)

A self-contained page (no server, opens from `file://`) with:

- **Freshness highlighting** — roles posted within the **last 7 days** get a
  green "New" badge and a highlighted edge; a "Past week only" toggle filters to
  just those.
- **Live filters** — search box (title/company), source dropdown, cluster chips,
  a min-score slider, and status toggles.
- **Sorting** — score (high→low / low→high), newest first, or company A→Z.
- **Per-job actions** — **Apply ↗** (opens the posting and marks it applied),
  **☆ Save**, and **Not interested** — which opens a **text box to record *why***
  (e.g. "requires 5+ yrs", "wrong city"). Decisions persist keyed by each job's
  stable fingerprint, so they survive re-runs. When hosted (`serve`), they're
  stored **server-side** in the database, shared across everyone using the URL.
- **Copy & clear "not interested"** — one button copies all your not-interested
  jobs *with their reasons* to the clipboard (as JSON) and clears them, so you
  can feed that rejection feedback back into tuning `config.yaml`
  (`exclude_keywords`, locations, `min_score`, …).
- **Stats bar** — totals for new-this-week / applied / saved / not-interested.
- **Export / Import** your decisions as JSON (to back up or move between
  machines), plus a Reset button.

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
  because Indeed India returns Karnataka as `KA, IN`. Ships with **Bangalore**,
  **Delhi**, and the **Delhi NCR** cities (Noida, Gurugram/Gurgaon, Ghaziabad,
  Faridabad). The query-based sources (Adzuna, JSearch, Jooble, JobSpy) search
  each metro in their `wheres`/`locations` lists — add or remove cities there.
- **`search.regions`** — groups each job into a region shown/filterable in the
  outputs (e.g. **Bangalore**, **Delhi**, **Delhi NCR**). List the more specific
  group (Delhi NCR) before the broader one (Delhi). The dashboard gets a region
  dropdown and each job a region badge; the CSV gets a `region` column.
- **`search.max_experience_years`** (default `2`) — parses the required years of
  experience from each job description and drops postings that ask for more.
  Roles that don't state experience, or that say fresher / entry-level /
  "2+ years", are kept. Ages ("clients aged 18 years") and hours ("500 hours")
  are ignored — a number only counts when it's near an experience keyword. Set
  to `null` to disable. The parsed value appears in the CSV (`min_experience`)
  and as a badge on each dashboard card.
- **`search.require_title_match`** (default `true`) — only keep jobs whose
  **title** matches one of your keywords. This drops unrelated roles (VP
  Engineering, Data Analyst, Customer Success Manager, …) that merely mention a
  keyword like "wellbeing" in the job description. Set to `false` to also allow
  strong description-only matches.
- **`search.exclude_keywords`** — any of these in a job **title** drops it. Used to
  kill mislabelled edtech-sales roles ("Admission Counsellor", "Academic
  Counsellor", "Business Development", telecaller, etc.).
- **`search.min_score` / `max_age_days`** — how strict, and how fresh. Defaults
  are quality-first: `min_score: 45` and `max_age_days: 7` (postings older than a
  week are dropped). Technical roles (SQL / data / engineering) are excluded both
  by title (`exclude_keywords`) and by scanning the description for strong tech
  markers, so keyword overlap alone won't pull in out-of-domain jobs.
- **`verify_links`** (top level, default `true`) — every application link is
  HTTP-checked and clearly-dead ones (404/410 or connection failures) are dropped
  before reporting. Boards that block bots (403/429) are kept as "unverified".
  Disable with `--no-verify-links` for a faster run.
- **`sources.*.enabled`** — turn each source on/off.

> **Naukri note:** JobSpy's Naukri endpoint returns `HTTP 406 recaptcha required`
> and is intentionally omitted from `jobspy.sites`. Naukri listings are instead
> reached via Adzuna and often re-posted on LinkedIn/Indeed.

### Credentials (kept out of the file)

Values written as `${VAR}` are read from the environment:

```bash
export ADZUNA_APP_ID=xxxx          # free at https://developer.adzuna.com
export ADZUNA_APP_KEY=xxxx
export RAPIDAPI_KEY=xxxx            # free tier: rapidapi.com/.../api/jsearch
export JOOBLE_API_KEY=xxxx          # instant free key: jooble.org/api/about
# optional notifications:
export SMTP_HOST=... SMTP_USER=... SMTP_PASSWORD=... NOTIFY_EMAIL=you@example.com
export SLACK_WEBHOOK_URL=https://hooks.slack.com/...
```

### Targeting specific employers (Greenhouse / Lever / Ashby)

Some wellness/therapy employers host careers pages on these ATSs. The shipped
config already includes **verified** boards that carry India/remote roles:

- `lever/lyrahealth` — **Lyra Health**, which posts real Bengaluru/India
  "Affiliate EAP Counsellor" and "Psychology Counsellor" roles.
- `greenhouse/wellthy` — Wellthy Therapeutics (APAC/India presence).

Most India-native startups (Amaha, YourDost, **Intellect**, Lissun, Rocket
Health, Kaha Mind, Allo Health) do **not** use these ATSs — they're reached via
the `jobspy` and `adzuna` sources instead.

To discover and verify more boards, run the included probe:

```bash
python scripts/probe_ats.py
```

It tries a list of candidate company slugs against all five ATSs (Greenhouse,
Lever, Ashby, SmartRecruiters, Recruitee) and prints which resolve, how many
relevant roles they carry, and how many look India/remote-relevant. Add any
verified token under the matching `sources.<ats>.companies`/`boards`/`orgs`.
Unknown/incorrect tokens are skipped silently.

## Hosting the dashboard for someone else (server-side decisions)

By default the dashboard is a static file and each person's Apply/Save/Not-interested
decisions live in *their* browser. To let another person operate the list from a
shared URL — with **all decisions stored on the server, not their device**, and
essentially no computation on their end — run it as a small web app:

```bash
pip install -r requirements.txt -r requirements-web.txt
python -m jobsearch.cli run          # generates output/jobs.json + jobs.db
python -m jobsearch.cli serve        # http://localhost:8000
```

The app serves the same dashboard but persists every decision to the SQLite DB
(`output/jobs.db`) via a small API (`/api/decisions`). Anyone opening the URL
shares the same live state.

### Free ways to host it

- **Your machine + a free tunnel (simplest, fully free, durable).** Run
  `python -m jobsearch.cli serve`, then expose it with a free
  [Cloudflare Tunnel](https://developers.cloudflare.com/pages/how-to/preview-with-cloudflare-tunnel/):
  `cloudflared tunnel --url http://localhost:8000`. You get a public HTTPS URL to
  share. Decisions save to your local `jobs.db` (persistent, no third-party DB).
  The only requirement is that your machine is on while they use it.
- **Render free tier** — `render.yaml` and a `Dockerfile` are included; deploy via
  *New > Blueprint*. The free plan sleeps when idle (first hit is slow) and has an
  ephemeral disk, so mount a persistent disk or use the tunnel option above if you
  need decisions to survive redeploys.
- **Any Docker host** (Fly.io, Hugging Face Spaces, a small VPS) using the
  `Dockerfile`. Set `JOBSEARCH_DB` to a persistent path/volume for durability.

For cloud hosts, bake the latest `output/jobs.json` into the deploy (re-deploy to
refresh listings); the tunnel option avoids this since the file is already local.

### Always-on free deploy (no terminal, laptop can be off)

Host the dashboard 24/7 on a free platform so a helper can use it anytime:

1. **Deploy to Render (free).** In Render: **New → Blueprint**, connect this repo.
   It reads `render.yaml` + `Dockerfile` and serves the dashboard from the
   committed `data/jobs.json`. You get a permanent URL like
   `https://jobsearch-dashboard.onrender.com`. (Free plan sleeps when idle — the
   first visit after a quiet spell takes ~30–60s to wake, then it's fast.)
2. **Auto-refresh the listings (optional, no terminal ever).** The included
   GitHub Action **“Refresh job listings”** re-runs the search on a daily
   schedule (and on demand) using the API sources and commits `data/jobs.json`.
   Add repo **Secrets** (`RAPIDAPI_KEY`, `JOOBLE_API_KEY`) for fuller results.
   To have the live site pick up new data **without redeploying** (so decisions
   aren't reset), set `JOBSEARCH_JOBS_URL` on Render to the raw URL of
   `data/jobs.json` (see `render.yaml`).

Refresh manually anytime from the repo's **Actions** tab → *Run workflow*, or
locally in one step:

```bash
python -m jobsearch.cli run --publish      # writes data/jobs.json too
git add data/jobs.json && git commit -m "Refresh listings" && git push
```

`--publish` writes the run's results into the tracked `data/jobs.json` that the
hosted site serves, so a `git push` updates the live dashboard.

**One-command refresh:** `./scripts/refresh.sh` pulls latest, runs with
`--publish`, and commits/pushes — always pulling first so you never hit a
`data/jobs.json` push conflict with the scheduled Action. It **merges** by
default — it unions with the existing file and only drops roles that have expired
(`max_age_days`) or been marked "not interested" — so a thin run (e.g. the
API-only CI refresh, which can't use JobSpy) never wipes richer results from a
local run. Pass `--replace` to overwrite instead.

**Decision durability (important for an always-on site).** Render's free disk is
ephemeral, so Apply/Save/Not-interested marks would reset when the instance
restarts. Two free ways to keep them durable:

- **Turso** (no credit card) — a free hosted SQLite-compatible database. Create a
  DB, then set `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` on the host. The app
  stores all decisions there. Set the **same** two env vars locally so your
  `run` reads the shared decisions too (see auto-feedback below).
- **Fly.io** with a persistent volume (needs a card on file, no charge under free
  limits) — deploy with the included `fly.toml`; decisions live on the volume, no
  external DB required.

JobSpy (LinkedIn/Indeed) is disabled in the cloud/CI — those portals block
datacenter IPs — so cloud results come from the API sources; run locally for
LinkedIn/Indeed coverage.

### Auto-feedback loop (rejections improve future runs)

When someone clicks **Copy & clear "not interested"**, those jobs are recorded as
feedback. On the next `python -m jobsearch.cli run`, any role marked not-interested
is **automatically suppressed** so it never resurfaces (matched by the job's stable
fingerprint). This reads the shared decision store, so:

- **Local-only / tunnel:** decisions live in your local `jobs.db` — the loop just
  works.
- **Always-on host + Turso:** set the same `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN`
  locally, and your `run` will suppress roles that the *other person* rejected on
  the hosted site.

Disable with `suppress_not_interested: false` in `config.yaml`. (The Copy & clear
button also still gives you the rejection reasons as JSON to hand-tune
`exclude_keywords` for broader patterns.)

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

## Troubleshooting

**Corporate VPN / proxy (`CERTIFICATE_VERIFY_FAILED`)** — handled automatically.
Behind a VPN that inspects TLS, Python's bundled certificates reject the
connection. The tool detects this and, on the first certificate error,
switches to your **OS trust store** (via `truststore`) and retries — so it
self-heals with no configuration. Just make sure `truststore` is installed
(it's in `requirements.txt`, Python 3.10+). Machines that don't need it are never
touched, so this won't cause issues on a normal network.

Overrides (rarely needed):
- `JOBSEARCH_SYSTEM_CERTS=1` — force the OS trust store on at startup.
- `JOBSEARCH_NO_SYSTEM_CERTS=1` — disable the auto-switch entirely (e.g. if a
  specific Python build hits `maximum recursion depth exceeded` from
  `truststore`; then instead disconnect the VPN or set `SSL_CERT_FILE`).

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
