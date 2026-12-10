"use strict";

const byId = id => document.getElementById(id);
const inr = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", minimumFractionDigits: 0, maximumFractionDigits: 2,
});
const regionNames = ["All areas", "Delhi", "Noida", "Gurgaon", "Nearby NCR"];
const sourceNames = {
  linkedin: "LinkedIn", indeed: "Indeed", google: "Google Jobs", glassdoor: "Glassdoor",
  naukri: "Naukri", adzuna: "Adzuna", jsearch: "JSearch", jooble: "Jooble",
  careerjet: "Careerjet",
};
let selectedRegion = regionNames[0];
let snapshot = null;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function salaryText(job) {
  if (!job.pay) return job.pay_text ? "Pay stated, monthly take-home unverified" : "Unspecified";
  const {min, max, basis} = job.pay;
  let amount = min === max ? inr.format(min) : "";
  if (min !== max) {
    if (min === null) amount = `Up to ${inr.format(max)}`;
    else if (max === null) amount = `From ${inr.format(min)}`;
    else amount = `${inr.format(min)}–${inr.format(max)}`;
  }
  return `${amount}/month · ${basis === "take-home" ? "stated take-home" : "advertised, take-home unverified"}`;
}

function appendFact(list, label, value, note) {
  const row = element("div");
  const data = element("dd", value);
  if (note) data.append(element("small", note));
  row.append(element("dt", label), data);
  list.append(row);
}

function jobCard(job) {
  const card = element("article");
  card.append(element("p", job.role, "role"), element("h3", job.title));
  card.append(element("p", [job.company, job.location].filter(Boolean).join(" · "), "location"));
  const facts = element("dl", "", "meta");
  appendFact(facts, "Pay", salaryText(job), job.pay_text);
  appendFact(facts, "Workweek", job.working_days ? `${job.working_days} days` : "Unspecified", job.schedule);
  appendFact(facts, "Experience", job.experience === null
    ? "Unspecified" : job.experience === 0 ? "Entry-level accepted" : `${job.experience}+ years`);
  card.append(facts);
  if (job.expectations.length) {
    const details = element("details");
    const list = element("ul");
    for (const item of job.expectations) list.append(element("li", item));
    details.append(element("summary", "From the job description"), list);
    card.append(details);
  }
  const footer = element("div", "", "card-footer");
  footer.append(element("span", [sourceNames[job.source] ?? job.source, job.posted_at].filter(Boolean).join(" · ")));
  const link = element("a", "View original listing");
  const url = new URL(job.url);
  if (["http:", "https:"].includes(url.protocol)) {
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute("aria-label", `View original listing for ${job.title}`);
    footer.append(link);
  }
  card.append(footer);
  return card;
}

function render() {
  if (!snapshot) return;
  const query = byId("query").value.trim().toLowerCase();
  const schedule = byId("schedule").value;
  const onlyConfirmed = byId("confirmed").checked;
  const filtered = snapshot.jobs.filter(job =>
    (selectedRegion === "All areas" || job.region === selectedRegion) &&
    (!schedule || String(job.working_days ?? "unknown") === schedule) &&
    (!onlyConfirmed || job.pay_confirmed) &&
    [job.title, job.company, job.location, job.role].join(" ").toLowerCase().includes(query));
  byId("list").replaceChildren(...filtered.map(jobCard));
  byId("count").textContent = `${filtered.length} of ${snapshot.jobs.length} listings`;
  byId("empty").hidden = filtered.length > 0;
  byId("empty").textContent = snapshot.jobs.length
    ? "No listings match these filters."
    : "There are no published matches yet.";
}

function renderRegions() {
  for (const region of regionNames) {
    const size = region === "All areas"
      ? snapshot.jobs.length : snapshot.jobs.filter(job => job.region === region).length;
    const button = element("button", `${region} · ${size}`);
    button.type = "button";
    button.setAttribute("aria-pressed", String(region === selectedRegion));
    button.addEventListener("click", () => {
      selectedRegion = region;
      for (const item of byId("regions").children) {
        item.setAttribute("aria-pressed", String(item === button));
      }
      render();
    });
    byId("regions").append(button);
  }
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
    byId("criteria").textContent = `Five-day roles appear first. Stated take-home must exceed ${inr.format(snapshot.minimum_take_home)}/month. Six-day roles require at least ${inr.format(snapshot.six_day_minimum_take_home)}/month in stated take-home. Listings with unverified pay are labelled.`;
    const sources = Object.keys(snapshot.sources).map(name => sourceNames[name] ?? name);
    if (sources.length) byId("sources").textContent = `Sources that returned listings on the latest scan: ${sources.join(", ")}.`;
    renderRegions();
    render();
  } catch (error) {
    byId("updated").textContent = "Listings unavailable";
    byId("empty").textContent = "The job feed could not be loaded. Try refreshing the page.";
    byId("empty").hidden = false;
    console.error(error);
  }
}

byId("filters").addEventListener("submit", event => event.preventDefault());
byId("query").addEventListener("input", render);
byId("schedule").addEventListener("change", render);
byId("confirmed").addEventListener("change", render);
start();
