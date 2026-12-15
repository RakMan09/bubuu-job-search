"use strict";

const byId = id => document.getElementById(id);
const inr = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", minimumFractionDigits: 0, maximumFractionDigits: 2,
});
const regionNames = ["All areas", "Delhi", "Noida", "Gurgaon", "Nearby NCR", "Remote", "Location Unspecified"];
const sourceNames = {
  linkedin: "LinkedIn", indeed: "Indeed", google: "Google Jobs", glassdoor: "Glassdoor",
  naukri: "Naukri", adzuna: "Adzuna", jsearch: "JSearch", jooble: "Jooble", careerjet: "Careerjet",
};
const payStops = [
  ...Array.from({length: 21}, (_, i) => i * 5000),
  ...Array.from({length: 15}, (_, i) => 110000 + i * 10000),
  ...Array.from({length: 9}, (_, i) => 300000 + i * 50000),
];
const unbounded = payStops.length;
let selectedRegion = regionNames[0];
let snapshot = null;

function sourceName(source) {
  const [provider, board] = source.split(":");
  const platforms = {lever: "Lever", workable: "Workable", greenhouse: "Greenhouse", ashby: "Ashby", smartrecruiters: "SmartRecruiters"};
  return sourceNames[source] ?? (board && platforms[provider] ? `${platforms[provider]} · ${board}` : source);
}

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function salaryText(job) {
  if (!job.pay) return job.pay_text ? "Amount unclear" : "Unspecified";
  const {min, max, basis} = job.pay;
  let amount = min === max ? inr.format(min) : "";
  if (min !== max) {
    if (min === null) amount = `Up to ${inr.format(max)}`;
    else if (max === null) amount = `From ${inr.format(min)}`;
    else amount = `${inr.format(min)}–${inr.format(max)}`;
  }
  return `${amount}/mo · ${basis === "take-home" ? "stated take-home" : "advertised"}`;
}

function duration(years) {
  if (years > 0 && years < 1) {
    const months = Math.round(years * 12);
    return `${months} ${months === 1 ? "month" : "months"}`;
  }
  return `${years} ${years === 1 ? "year" : "years"}`;
}

function experienceText(job) {
  if (job.experience === null) return "Unspecified";
  if (job.experience_max !== null && job.experience_max !== undefined) {
    if (!job.experience) return `Up to ${duration(job.experience_max)}`;
    if (job.experience === job.experience_max) return duration(job.experience);
    const low = duration(job.experience);
    const high = duration(job.experience_max);
    if (job.experience >= 1) return `${job.experience}–${high}`;
    return `${low} to ${high}`;
  }
  if (job.experience === 0) return "Entry-level accepted";
  return job.experience_open ? `${job.experience}+ ${job.experience === 1 ? "year" : "years"}` : duration(job.experience);
}

function fact(label, value, note) {
  const cell = element("div", "", "fact");
  cell.append(element("span", label, "mobile-label"), element("strong", value));
  if (note) cell.append(element("small", note));
  return cell;
}

const evidenceNames = {
  pay: "Pay", workweek: "Workweek", experience: "Experience", location: "Location",
  work_mode: "Work arrangement", posted_at: "Posting date", employment_type: "Employment type",
  expectations: "Responsibilities",
};

function jobDetails(job) {
  const entries = Object.entries(job.evidence ?? {});
  if (!entries.length && !job.expectations?.length) return null;
  const details = element("details", "", "job-evidence");
  details.append(element("summary", entries.length ? "Job details and evidence" : "Job details"));
  if (entries.length) {
    const fields = element("dl", "", "evidence-fields");
    for (const [field, record] of entries) {
      fields.append(element("dt", evidenceNames[field] ?? field));
      const value = element("dd", record.text);
      const link = element("a", record.kind);
      if (/^https?:\/\//i.test(record.url)) {
        link.href = record.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.setAttribute("aria-label", `${evidenceNames[field] ?? field} evidence for ${job.title}`);
        value.append(link);
      }
      fields.append(value);
    }
    details.append(fields);
  }
  if (job.expectations?.length) {
    const excerpts = element("ul");
    for (const item of job.expectations) excerpts.append(element("li", item));
    details.append(excerpts);
  }
  return details;
}

function renderEmployers(entries) {
  if (!entries?.length) return;
  byId("employer-watchlist").hidden = false;
  const auto = entries.filter(entry => entry.provider).length;
  byId("employer-summary").textContent = `Employer watchlist · ${auto} automatic · ${entries.length - auto} manual`;
  const groups = new Map();
  for (const entry of entries) {
    if (!groups.has(entry.category)) groups.set(entry.category, []);
    groups.get(entry.category).push(entry);
  }
  byId("employer-groups").replaceChildren(...Array.from(groups, ([category, employers]) => {
    const section = element("section", "", "employer-group");
    const list = element("ul");
    for (const employer of employers) {
      const row = element("li");
      const link = element("a", employer.name);
      if (/^https?:\/\//i.test(employer.url)) {
        link.href = employer.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      }
      const status = employer.status === "manual" ? "Manual" : employer.status === "checked"
        ? `Automatic · ${employer.matches || 0} matching ${employer.matches === 1 ? "job" : "jobs"}`
        : employer.status === "partial" ? "Automatic · some details unavailable" : "Automatic · feed returned no data";
      row.append(link, element("small", status));
      list.append(row);
    }
    section.append(element("h3", category), list);
    return section;
  }));
}

const familyStates = new Map();
let defaultFamilyOpen = true;

const calendarDate = new Intl.DateTimeFormat("en-IN", {dateStyle: "medium", timeZone: "UTC"});
const indiaDateTime = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "medium", timeZone: "Asia/Kolkata",
});

const indiaDay = new Intl.DateTimeFormat("en", {
  timeZone: "Asia/Kolkata", year: "numeric", month: "numeric", day: "numeric",
});
const hourMs = 3600000;
const dayMs = 24 * hourMs;
let renderedPostingClock;

function postingClock(now = Date.now()) {
  const parts = Object.fromEntries(indiaDay.formatToParts(now).map(part => [part.type, Number(part.value)]));
  return {now, today: Date.UTC(parts.year, parts.month - 1, parts.day)};
}

function postingDayLabel(days) {
  if (days === 0) return "Today";
  return days === 1 ? "Yesterday" : `${days} days ago`;
}

function postingSelection() {
  const mode = byId("posting-age").value;
  const amount = mode ? Number(byId(`posting-${mode}`).value) : 0;
  return {mode, amount};
}

function updatePostingControls() {
  const selection = postingSelection();
  for (const unit of ["days", "hours"]) {
    byId(`posting-${unit}-window`).hidden = selection.mode !== unit;
  }
  if (!selection.mode) return;
  const label = selection.mode === "days" ? postingDayLabel(selection.amount)
    : `Last ${selection.amount} ${selection.amount === 1 ? "hour" : "hours"}`;
  byId(`posting-${selection.mode}-label`).value = label;
  byId(`posting-${selection.mode}`).setAttribute("aria-valuetext", label);
}

function matchesPostingAge(value, selection, clock) {
  if (!selection.mode) return true;
  if (!value) return false;
  if (selection.mode === "days") {
    return clock.today - Date.parse(value.slice(0, 10)) === selection.amount * dayMs;
  }
  const elapsed = clock.now - Date.parse(value);
  return value.length > 10 && elapsed >= 0 && elapsed <= selection.amount * hourMs;
}

function postingLabel(value, estimated, clock, absolute) {
  // The feed expresses zoned timestamps in IST and leaves calendar-only dates intact.
  const days = (clock.today - Date.parse(value.slice(0, 10))) / dayMs;
  const elapsed = clock.now - Date.parse(value);
  let label = days < 0 ? absolute : postingDayLabel(days);
  if (days >= 0 && days <= 1 && value.length > 10 && elapsed >= 0) {
    const hours = Math.floor(elapsed / hourMs);
    const minutes = Math.floor(elapsed / 60000);
    const age = hours ? `${hours} ${hours === 1 ? "hour" : "hours"} ago`
      : minutes ? `${minutes} ${minutes === 1 ? "minute" : "minutes"} ago` : "Just now";
    label += ` · ${age}`;
  }
  return estimated ? `${label} (approx.)` : label;
}

function postingTime(job, clock) {
  const date = new Date(job.posted_at || NaN);
  if (!Number.isFinite(date.getTime())) return null;
  const time = element("time", "", "job-posted");
  time.dateTime = job.posted_at;
  time.dataset.absolute = job.posted_at.length === 10 ? calendarDate.format(date) : `${indiaDateTime.format(date)} IST`;
  time.dataset.estimated = String(Boolean(job.posted_at_estimated));
  time.title = `Posted ${time.dataset.absolute}${job.posted_at_estimated ? " (approx.)" : ""}`;
  time.textContent = postingLabel(time.dateTime, job.posted_at_estimated, clock, time.dataset.absolute);
  return time;
}

function refreshPostingTimes() {
  if (document.hidden || !renderedPostingClock) return;
  const clock = postingClock();
  const selection = postingSelection();
  const resultChanged = selection.mode && snapshot.jobs.some(job =>
    matchesPostingAge(job.posted_at, selection, clock) !== matchesPostingAge(job.posted_at, selection, renderedPostingClock));
  if (resultChanged) {
    render();
    return;
  }
  for (const time of byId("list").querySelectorAll(".job-posted")) {
    const next = postingLabel(time.dateTime, time.dataset.estimated === "true", clock, time.dataset.absolute);
    if (next !== time.textContent) time.textContent = next;
  }
  renderedPostingClock = clock;
}

function jobRow(job, clock) {
  const row = element("article", "", "job-row");
  const info = element("div", "", "job-info");
  info.append(element("h4", job.title));
  let location = job.location || job.region;
  if (job.region === "Location Unspecified") location = "Location unspecified";
  if (job.region === "Remote" && !/remote/i.test(location)) location = `Remote · ${location}`;
  info.append(element("p", [job.company, location].filter(Boolean).join(" · "), "location"));
  if (job.reviewed) info.append(element("small", "Reviewed", "review-badge"));
  if (job.reviewWarning) info.append(element("small", job.reviewWarning, "review-warning"));
  if (job.employer_watch || job.employment_type) {
    info.append(element("small", [job.employer_watch ? "Employer feed" : "", job.employment_type].filter(Boolean).join(" · ")));
  }
  if (job.source === "adzuna" || job.adzuna_attribution) {
    const attribution = element("a", "Adzuna", "adzuna-attribution");
    attribution.href = "https://www.adzuna.co.uk/";
    info.append(attribution);
  }
  const details = jobDetails(job);
  if (details) info.append(details);
  const score = element("details", "", "job-score");
  const breakdown = job.score_breakdown;
  if (breakdown) {
    const adjusted = JobTracker.score(job);
    const scoreLabel = element("summary", `${adjusted}/100`);
    scoreLabel.setAttribute("aria-label", `Match score ${adjusted} out of 100. Show breakdown`);
    score.append(scoreLabel, element("small", `Pay ${breakdown.pay}/40 · Workweek ${breakdown.workweek}/25 · Experience ${breakdown.experience}/20 · Location ${breakdown.location}/15`));
  }
  if (breakdown && JobTracker.score(job) !== job.score) score.append(element("small", `Private feedback −${job.score - JobTracker.score(job)}`));
  const action = element("div", "", "job-action");
  const link = element("a", "View job");
  if (/^https?:\/\//i.test(job.url)) {
    link.href = job.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute("aria-label", `View original listing for ${job.title}`);
    action.append(link);
  }
  action.append(element("small", sourceName(job.source)));
  const posted = postingTime(job, clock);
  if (posted) action.append(posted);
  action.append(JobTracker.jobButton(job), JobReview.jobButton(job));
  row.append(
    info,
    score,
    fact("Monthly pay", salaryText(job), job.pay_text),
    fact("Workweek", job.working_days ? `${job.working_days} days` : job.schedule || "Unspecified"),
    fact("Experience", experienceText(job)),
    action,
  );
  return row;
}

function groupRows(rows, clock) {
  const groups = new Map();
  const grouped = byId("group-by-family").checked;
  for (const job of rows) {
    const family = grouped ? job.role_family || "Other roles" : "All matched roles";
    if (!groups.has(family)) groups.set(family, []);
    groups.get(family).push(job);
  }
  byId("toggle-families").hidden = !grouped || !groups.size;
  return Array.from(groups, ([family, items]) => {
    const section = element(grouped ? "details" : "section", "", "job-group");
    if (grouped) {
      section.open = familyStates.get(family) ?? defaultFamilyOpen;
      section.addEventListener("toggle", () => {
        if (section.isConnected) familyStates.set(family, section.open);
      });
      const summary = element("summary");
      summary.append(element("h3", `${family} · ${items.length}`));
      section.append(summary);
    }
    const columns = element("div", "", "job-columns");
    columns.setAttribute("aria-hidden", "true");
    for (const label of ["Job", "Match score", "Monthly pay", "Workweek", "Experience", "Listing"]) {
      columns.append(element("span", label));
    }
    section.append(columns, ...items.map(job => jobRow(job, clock)));
    return section;
  });
}

function payBounds() {
  const lower = +byId("pay-min").value;
  const upper = +byId("pay-max").value;
  return {min: payStops[lower], max: upper === unbounded ? Infinity : payStops[upper]};
}

function updatePayLabels(event) {
  const min = byId("pay-min");
  const max = byId("pay-max");
  if (+min.value > +max.value) {
    if (event?.target === min) max.value = min.value;
    else min.value = max.value;
  }
  const bounds = payBounds();
  const minLabel = bounds.min ? inr.format(bounds.min) : "No minimum";
  const maxLabel = bounds.max < Infinity ? inr.format(bounds.max) : "No maximum";
  byId("pay-min-label").value = minLabel;
  byId("pay-max-label").value = maxLabel;
  min.setAttribute("aria-valuetext", minLabel);
  max.setAttribute("aria-valuetext", maxLabel);
}

function filteredJobs(clock, selection) {
  const query = byId("query").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const filters = Object.fromEntries(["family", "role", "experience", "schedule", "pay-type", "source", "direct"]
    .map(key => [key, byId(key).value]));
  const bounds = payBounds();
  const payRangeActive = bounds.min > 0 || bounds.max < Infinity;
  return snapshot.jobs.map(job => JobReview.applyToJob(job, snapshot)).filter(job => {
    const schedule = job.working_days?.toString() ?? (job.schedule ? "variable" : "unknown");
    const experience = job.experience_band ?? "unknown";
    const source = sourceName(job.source);
    const text = [job.title, job.company, job.location, job.region, job.role, job.role_family, source,
      ...(job.expectations ?? [])].join(" ").toLowerCase();
    const payType = job.pay_confirmed ? "confirmed" : job.pay ? "advertised" : "unknown";
    return matchesPostingAge(job.posted_at, selection, clock) &&
      JobTracker.matchesStatus(job, byId("job-status-filter").value) &&
      (selectedRegion === "All areas" || job.region === selectedRegion) &&
      (!filters.family || job.role_family === filters.family) &&
      (!filters.role || job.role === filters.role) &&
      (!filters.experience || experience === filters.experience) &&
      (!filters.schedule || schedule === filters.schedule) &&
      (!filters.source || job.source === filters.source) &&
      (!filters.direct || Boolean(job.employer_watch)) &&
      (!filters["pay-type"] || payType === filters["pay-type"]) &&
      (!payRangeActive || (job.pay && (job.pay.min ?? 0) <= bounds.max && (job.pay.max ?? Infinity) >= bounds.min)) &&
      query.every(term => text.includes(term));
  });
}

function render() {
  if (!snapshot) return;
  const clock = postingClock();
  const filtered = filteredJobs(clock, postingSelection());
  const ordering = {
    experience: (a, b) => (a.experience ?? Infinity) - (b.experience ?? Infinity),
    recent: (a, b) => {
      const left = a.posted_at || "";
      const right = b.posted_at || "";
      return left === right ? JobTracker.score(b) - JobTracker.score(a) : left < right ? 1 : -1;
    },
    pay: (a, b) => (b.pay?.min ?? b.pay?.max ?? 0) - (a.pay?.min ?? a.pay?.max ?? 0),
  }[byId("sort").value];
  if (ordering) filtered.sort(ordering);
  byId("list").replaceChildren(...groupRows(filtered, clock));
  renderedPostingClock = clock;
  byId("count").textContent = `${filtered.length} of ${snapshot.jobs.length} listings`;
  byId("empty").hidden = filtered.length > 0;
  byId("empty").textContent = snapshot.jobs.length
    ? "No listings match these filters."
    : "There are no published matches yet.";
}

function renderRegions() {
  const regions = byId("regions");
  regions.replaceChildren();
  for (const region of regionNames) {
    const size = region === "All areas"
      ? snapshot.jobs.length : snapshot.jobs.filter(job => job.region === region).length;
    const button = element("button", `${region} · ${size}`);
    button.type = "button";
    button.setAttribute("aria-pressed", String(region === selectedRegion));
    button.addEventListener("click", () => {
      selectedRegion = region;
      for (const item of regions.children) item.setAttribute("aria-pressed", String(item === button));
      render();
    });
    regions.append(button);
  }
}

function populateSelect(select, items, labelFor = value => value) {
  const selected = select.value;
  while (select.options.length > 1) select.remove(1);
  for (const item of items) {
    const option = element("option", labelFor(item));
    option.value = item;
    select.append(option);
  }
  if (items.includes(selected)) select.value = selected;
}

function populateRoles() {
  const family = byId("family").value;
  const catalog = snapshot.role_families ?? {};
  const configured = family ? catalog[family] ?? [] : Object.values(catalog).flat();
  const observed = snapshot.jobs.filter(job => !family || job.role_family === family).map(job => job.role);
  populateSelect(byId("role"), Array.from(new Set([...configured, ...observed])).sort());
}

async function start() {
  try {
    const response = await fetch("./jobs.json", {cache: "no-cache"});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    snapshot = await response.json();
    if (!Array.isArray(snapshot.jobs)) throw new Error("Invalid jobs file");
    const updated = snapshot.updated_at && new Intl.DateTimeFormat("en-IN", {
      dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
    }).format(new Date(snapshot.updated_at));
    byId("updated").textContent = updated ? `Last refreshed ${updated} IST` : "Waiting for the first scan";
    byId("criteria").textContent = `The score gives up to 40 points for pay, 25 for workweek, 20 for experience, and 15 for location. The monthly pay target is ${inr.format(snapshot.score_target_pay ?? 40000)}. The take-home cutoff is above ${inr.format(snapshot.minimum_take_home)}, or at least ${inr.format(snapshot.six_day_minimum_take_home)} for six-day roles.`;
    const sources = Object.keys(snapshot.sources).map(name => sourceName(name));
    if (sources.length) byId("sources").textContent = `Sources in the latest scan: ${sources.join(", ")}.`;
    const families = new Set([...Object.keys(snapshot.role_families ?? {}),
      ...snapshot.jobs.map(job => job.role_family).filter(Boolean)]);
    populateSelect(byId("family"), Array.from(families));
    populateSelect(byId("source"), Array.from(new Set(snapshot.jobs.map(job => job.source))).sort(), name => sourceName(name));
    JobTracker.setCatalog(snapshot);
    JobReview.setCatalog(snapshot.jobs);
    renderEmployers(snapshot.employer_watchlist);
    populateRoles();
    renderRegions();
    render();
  } catch (error) {
    byId("updated").textContent = "Listings unavailable";
    byId("empty").textContent = "The job feed could not be loaded. Try refreshing the page.";
    byId("empty").hidden = false;
    console.error(error);
  }
}

byId("pay-min").max = unbounded - 1;
byId("pay-max").max = unbounded;
byId("pay-max").defaultValue = unbounded;
updatePayLabels();
updatePostingControls();
byId("filters").addEventListener("submit", event => event.preventDefault());
byId("filters").addEventListener("input", event => {
  if (!snapshot) return;
  if (event.target.id === "family") populateRoles();
  if (event.target.id.startsWith("pay-") && event.target.type === "range") updatePayLabels(event);
  if (event.target.id.startsWith("posting-")) updatePostingControls();
  render();
});
byId("sort").addEventListener("input", render);
byId("filters").addEventListener("reset", () => {
  if (!snapshot) return;
  setTimeout(() => {
    selectedRegion = regionNames[0];
    populateRoles();
    renderRegions();
    updatePayLabels();
    updatePostingControls();
    render();
  }, 0);
});
byId("toggle-families").addEventListener("click", event => {
  defaultFamilyOpen = event.currentTarget.textContent === "Expand all";
  familyStates.clear();
  event.currentTarget.textContent = defaultFamilyOpen ? "Collapse all" : "Expand all";
  render();
});
document.addEventListener("tracker:change", render);
document.addEventListener("visibilitychange", refreshPostingTimes);
setInterval(refreshPostingTimes, 60000);
start();
