"""Output writers: CSV, JSON, and an interactive HTML dashboard.

The HTML dashboard is a self-contained single file (no external assets, no
server) that runs from ``file://``. It supports live filtering, sorting,
freshness highlighting, and per-job actions (Apply / Save / Not interested)
that persist in the browser's localStorage — keyed by each job's stable
fingerprint — so your decisions survive re-runs and report regeneration.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .models import Job

CSV_FIELDS = [
    "match_level",
    "score",
    "region",
    "min_experience",
    "posted_at",
    "title",
    "company",
    "location",
    "rationale",
    "source",
    "matched_clusters",
    "salary",
    "link_ok",
    "url",
]


def write_csv(jobs: Iterable[Job], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for job in jobs:
            row = job.to_row()
            writer.writerow({k: row.get(k, "") for k in CSV_FIELDS})


def write_json(jobs: Iterable[Job], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([j.to_row() for j in jobs], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _job_payload(job: Job) -> dict:
    return {
        "id": job.fingerprint,
        "title": job.title or "Untitled role",
        "company": job.company or "",
        "location": job.location or "",
        "url": job.url or "",
        "source": job.source or "",
        "salary": job.salary or "",
        "score": int(job.score),
        "level": job.match_level or "",
        "region": job.region or "",
        "exp": job.experience_years,
        "rationale": job.rationale or "",
        "linkOk": job.link_ok,
        "remote": bool(job.remote),
        "clusters": job.matched_clusters,
        "keywords": job.matched_keywords,
        "posted": job.posted_at.astimezone(timezone.utc).isoformat() if job.posted_at else None,
    }


def payload_from_row(row: dict) -> dict:
    """Build a dashboard payload from a serialized ``to_row`` dict (e.g. jobs.json)."""
    def _split(v):
        return [s for s in (v or "").split(", ") if s]

    return {
        "id": row.get("fingerprint", ""),
        "title": row.get("title") or "Untitled role",
        "company": row.get("company", ""),
        "location": row.get("location", ""),
        "url": row.get("url", ""),
        "source": row.get("source", ""),
        "salary": row.get("salary", ""),
        "score": int(row.get("score") or 0),
        "level": row.get("match_level", ""),
        "region": row.get("region", ""),
        "exp": row.get("min_experience"),
        "rationale": row.get("rationale", ""),
        "linkOk": row.get("link_ok"),
        "remote": bool(row.get("remote")),
        "clusters": row.get("clusters") if isinstance(row.get("clusters"), list) else _split(row.get("matched_clusters")),
        "keywords": row.get("keywords") if isinstance(row.get("keywords"), list) else _split(row.get("matched_keywords")),
        "posted": row.get("posted") or row.get("posted_at") or None,
    }


def render_dashboard(payloads: list[dict], name: str, generated: str,
                     api_base: str | None = None, decisions: dict | None = None) -> str:
    """Render the dashboard HTML. If ``api_base`` is set the page persists
    decisions to that API instead of the browser's localStorage."""
    inject = ""
    if api_base:
        inject = (
            "<script>window.JOBSEARCH_API=" + json.dumps(api_base)
            + ";window.__DECISIONS__=" + json.dumps(decisions or {}, ensure_ascii=False)
            + ";</script>"
        )
    return (
        _TEMPLATE
        .replace("__TITLE__", _escape(str(name)))
        .replace("__GENERATED__", generated)
        .replace("__INJECT__", inject)
        .replace("__DATA__", json.dumps(payloads, ensure_ascii=False))
    )


def write_html(jobs: list[Job], path: Path, profile: dict | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    name = (profile or {}).get("name", "Job Search")
    doc = render_dashboard([_job_payload(j) for j in jobs], name, generated)
    path.write_text(doc, encoding="utf-8")


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ — Job Matches</title>
<style>
  :root {
    --bg:#f4f5f8; --panel:#ffffff; --ink:#1c1d22; --muted:#6b7280;
    --line:#e6e8ee; --brand:#3b4ef0; --brand-ink:#2536c8;
    --chip:#eef0ff; --chip-ink:#3340b0; --good:#0a7d34; --warn:#b26a00;
    --new:#0f8a5f; --new-bg:#e4f8ef; --danger:#c23b3b; --save:#d99400;
    --shadow:0 1px 3px rgba(20,20,40,.08);
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg:#0f1116; --panel:#181b22; --ink:#e9eaf0; --muted:#9aa1ad;
      --line:#262a33; --brand:#6f7bff; --brand-ink:#aab2ff; --chip:#20243a;
      --chip-ink:#aeb6ff; --good:#4ad07d; --new:#54d8a0; --new-bg:#123227;
      --shadow:0 1px 3px rgba(0,0,0,.4);
    }
  }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
         background:var(--bg); color:var(--ink); }
  header { padding:1.4rem 1.2rem .6rem; }
  h1 { margin:0; font-size:1.35rem; }
  .sub { color:var(--muted); font-size:.85rem; margin-top:.2rem; }
  .stats { display:flex; flex-wrap:wrap; gap:.5rem; margin:.9rem 0 0; }
  .stat { background:var(--panel); border:1px solid var(--line); border-radius:10px;
          padding:.5rem .8rem; box-shadow:var(--shadow); min-width:92px; }
  .stat b { display:block; font-size:1.15rem; }
  .stat span { color:var(--muted); font-size:.72rem; text-transform:uppercase; letter-spacing:.03em; }
  .toolbar { position:sticky; top:0; z-index:5; background:var(--bg);
             padding:.7rem 1.2rem; border-bottom:1px solid var(--line);
             display:flex; flex-wrap:wrap; gap:.6rem; align-items:center; }
  .toolbar input[type=search], .toolbar select {
    background:var(--panel); color:var(--ink); border:1px solid var(--line);
    border-radius:8px; padding:.45rem .6rem; font-size:.85rem; }
  .toolbar input[type=search] { min-width:220px; flex:1; }
  .toolbar label.inline { font-size:.82rem; color:var(--muted); display:flex; align-items:center; gap:.3rem; }
  .chips { display:flex; flex-wrap:wrap; gap:.35rem; align-items:center; padding:.6rem 1.2rem 0; }
  .chip-label { font-size:.72rem; color:var(--muted); text-transform:uppercase; letter-spacing:.03em; margin-right:.15rem; }
  .filter-chip { cursor:pointer; user-select:none; border:1px solid var(--line);
    background:var(--panel); color:var(--muted); border-radius:99px;
    padding:.25rem .7rem; font-size:.78rem; }
  .filter-chip.active { background:var(--chip); color:var(--chip-ink); border-color:transparent; font-weight:600; }
  .list { padding:1rem 1.2rem 4rem; display:flex; flex-direction:column; gap:.6rem; }
  .card { background:var(--panel); border:1px solid var(--line); border-left:4px solid transparent;
          border-radius:12px; padding:.8rem .9rem; box-shadow:var(--shadow);
          display:grid; grid-template-columns:64px 1fr auto; gap:.8rem; align-items:start; }
  .card.fresh { border-left-color:var(--new); }
  .card.applied { opacity:.7; }
  .card.saved { border-left-color:var(--save); }
  .scorebox { text-align:center; }
  .scorebox .num { font-size:1.3rem; font-weight:800; color:var(--good); font-variant-numeric:tabular-nums; }
  .scorebox .bar { height:5px; border-radius:3px; background:var(--line); margin-top:.3rem; overflow:hidden; }
  .scorebox .bar > i { display:block; height:100%; background:var(--brand); }
  .scorebox small { color:var(--muted); font-size:.62rem; }
  .role a { color:var(--brand-ink); text-decoration:none; font-weight:700; font-size:1rem; }
  .role a:hover { text-decoration:underline; }
  .meta { color:var(--muted); font-size:.82rem; margin-top:.25rem; display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; }
  .dot { width:3px; height:3px; border-radius:50%; background:var(--muted); display:inline-block; }
  .badge { font-size:.66rem; font-weight:700; padding:.12rem .45rem; border-radius:99px; text-transform:uppercase; letter-spacing:.03em; }
  .badge.new { background:var(--new-bg); color:var(--new); }
  .badge.remote { background:var(--chip); color:var(--chip-ink); }
  .badge.lvl.high { background:#e4f8ef; color:#0a7d34; }
  .badge.lvl.medium { background:#fff2d6; color:#8a5a00; }
  .badge.lvl.low { background:#eceef2; color:#6b7280; }
  .badge.dead { background:#fde5e5; color:#b42318; }
  .badge.exp { background:#eef0ff; color:#3340b0; }
  .why { margin-top:.35rem; font-size:.82rem; color:var(--ink); opacity:.85; font-style:italic; }
  .reasonnote { margin-top:.35rem; font-size:.8rem; color:var(--danger); }
  .reasonbox { display:flex; flex-direction:column; gap:.4rem; min-width:200px; }
  .reasonbox textarea { width:100%; min-height:64px; resize:vertical; border:1px solid var(--line);
    border-radius:8px; padding:.45rem .55rem; font:inherit; font-size:.82rem; background:var(--panel); color:var(--ink); }
  .reasonbtns { display:flex; gap:.35rem; }
  .clusters { margin-top:.4rem; display:flex; flex-wrap:wrap; gap:.25rem; }
  .cl { background:var(--chip); color:var(--chip-ink); font-size:.68rem; padding:.1rem .5rem; border-radius:99px; }
  .actions { display:flex; flex-direction:column; gap:.35rem; align-items:stretch; }
  .btn { cursor:pointer; border:1px solid var(--line); background:var(--panel); color:var(--ink);
         border-radius:8px; padding:.4rem .6rem; font-size:.78rem; font-weight:600; white-space:nowrap; }
  .btn:hover { border-color:var(--brand); }
  .btn.apply { background:var(--brand); color:#fff; border-color:transparent; }
  .btn.applied { background:var(--good); color:#fff; border-color:transparent; }
  .btn.hide { color:var(--danger); }
  .btn.save.on { background:var(--save); color:#fff; border-color:transparent; }
  .empty { text-align:center; color:var(--muted); padding:3rem 1rem; }
  .foot { padding:0 1.2rem 2rem; color:var(--muted); font-size:.75rem; }
  @media (max-width:640px){ .card{ grid-template-columns:52px 1fr; } .actions{ grid-column:1 / -1; flex-direction:row; flex-wrap:wrap; } }
</style>
</head>
<body>
  <header>
    <h1>__TITLE__ — Job Matches</h1>
    <div class="sub">Generated __GENERATED__ · decisions are saved in this browser</div>
    <div class="stats" id="stats"></div>
  </header>

  <div class="toolbar">
    <input type="search" id="q" placeholder="Search title or company…">
    <select id="source"><option value="">All sources</option></select>
    <select id="level">
      <option value="">All matches</option>
      <option value="High">High only</option>
      <option value="HighMed">High + Medium</option>
    </select>
    <select id="sort">
      <option value="score">Sort: Score (high→low)</option>
      <option value="date">Sort: Newest first</option>
      <option value="company">Sort: Company (A→Z)</option>
      <option value="score_asc">Sort: Score (low→high)</option>
    </select>
    <label class="inline">Min score
      <input type="range" id="minScore" min="0" max="100" value="0" step="5">
      <span id="minScoreVal">0</span>
    </label>
    <label class="inline"><input type="checkbox" id="freshOnly"> Past week only</label>
    <label class="inline"><input type="checkbox" id="showApplied" checked> Applied</label>
    <label class="inline"><input type="checkbox" id="showHidden"> Show hidden</label>
    <label class="inline"><input type="checkbox" id="savedOnly"> ★ Saved only</label>
    <button class="btn" id="exportNI">Copy &amp; clear “not interested”</button>
    <button class="btn" id="exportBtn">Export decisions</button>
    <label class="btn" for="importFile" style="margin:0">Import<input type="file" id="importFile" accept="application/json" hidden></label>
    <button class="btn" id="resetBtn">Reset</button>
  </div>

  <div class="chips" id="regionChips"><span class="chip-label">Region</span></div>
  <div class="chips" id="clusterChips"><span class="chip-label">Cluster</span></div>
  <div class="list" id="list"></div>
  <div class="foot" id="foot"></div>

__INJECT__
<script>
const JOBS = __DATA__;
const BY_ID = Object.fromEntries(JOBS.map(j => [j.id, j]));
const API = (typeof window !== "undefined" && window.JOBSEARCH_API) ? window.JOBSEARCH_API : null;
const STORE_KEY = "jobsearch:decisions:v1";
const WEEK_MS = 7 * 24 * 3600 * 1000;

let decisions = load();
let activeClusters = new Set();
let activeRegions = new Set();
let reasonFor = null;   // id of the card currently entering a "not interested" reason

function load(){
  if(API){ return window.__DECISIONS__ || {}; }        // server-provided, persisted server-side
  try { return JSON.parse(localStorage.getItem(STORE_KEY)) || {}; } catch(e){ return {}; }
}
function save(){ if(API) return; localStorage.setItem(STORE_KEY, JSON.stringify(decisions)); }
function dec(id){ return decisions[id] || {}; }
function setDec(id, patch){
  decisions[id] = Object.assign({}, decisions[id], patch);
  if(API){
    fetch(API + "/decisions/" + encodeURIComponent(id), {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify(decisions[id])
    }).catch(() => {});
  } else { save(); }
  render(); renderStats();
}

function daysOld(posted){
  if(!posted) return null;
  const t = Date.parse(posted);
  if(isNaN(t)) return null;
  return Math.floor((Date.now() - t) / (24*3600*1000));
}
function isFresh(job){ const d = daysOld(job.posted); return d !== null && d <= 7; }
function agoLabel(job){
  const d = daysOld(job.posted);
  if(d === null) return "date n/a";
  if(d <= 0) return "today";
  if(d === 1) return "1 day ago";
  if(d < 30) return d + " days ago";
  return Math.floor(d/30) + "mo ago";
}
function esc(s){ return (s||"").replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }

// -------- controls --------
const el = id => document.getElementById(id);
["q","source","level","sort","minScore","freshOnly","showApplied","showHidden","savedOnly"].forEach(id => {
  el(id).addEventListener("input", () => { if(id==="minScore") el("minScoreVal").textContent = el("minScore").value; render(); });
});
el("resetBtn").addEventListener("click", () => {
  if(!confirm("Clear all Applied / Saved / Not-interested decisions?")) return;
  decisions = {};
  if(API){ fetch(API + "/decisions/reset", {method:"POST"}).catch(() => {}); } else { save(); }
  render(); renderStats();
});
el("exportNI").addEventListener("click", () => exportNotInterested());
el("exportBtn").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify(decisions,null,2)], {type:"application/json"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
  a.download = "job-decisions.json"; a.click();
});
el("importFile").addEventListener("change", e => {
  const f = e.target.files[0]; if(!f) return;
  const r = new FileReader();
  r.onload = () => { try { decisions = Object.assign(decisions, JSON.parse(r.result)); save(); render(); renderStats(); } catch(err){ alert("Invalid file"); } };
  r.readAsText(f);
});

// source dropdown + region/cluster chips (multi-select: click to toggle)
(function initFacets(){
  const sources = [...new Set(JOBS.map(j => j.source))].sort();
  sources.forEach(s => { const o=document.createElement("option"); o.value=s; o.textContent=s; el("source").appendChild(o); });

  const regions = [...new Set(JOBS.map(j => j.region).filter(Boolean))].sort();
  const rbox = el("regionChips");
  regions.forEach(r => {
    const chip=document.createElement("span"); chip.className="filter-chip"; chip.textContent=r;
    chip.onclick = () => { chip.classList.toggle("active"); if(activeRegions.has(r)) activeRegions.delete(r); else activeRegions.add(r); render(); };
    rbox.appendChild(chip);
  });

  const clusters = [...new Set(JOBS.flatMap(j => j.clusters))].sort();
  const box = el("clusterChips");
  clusters.forEach(c => {
    const chip=document.createElement("span"); chip.className="filter-chip"; chip.textContent=c.replace(/_/g," ");
    chip.onclick = () => { chip.classList.toggle("active"); if(activeClusters.has(c)) activeClusters.delete(c); else activeClusters.add(c); render(); };
    box.appendChild(chip);
  });
})();

// -------- actions --------
function apply(id){ const j = BY_ID[id]; setDec(id,{applied:true, appliedAt:Date.now()}); if(j && j.url) window.open(j.url,"_blank","noopener"); }
function toggleApplied(id){ setDec(id,{applied:!dec(id).applied}); }
function askReason(id){ reasonFor = id; render(); const t = document.getElementById("reason-"+id); if(t) t.focus(); }
function cancelReason(){ reasonFor = null; render(); }
function saveReason(id){
  const t = document.getElementById("reason-"+id);
  const reason = t ? t.value : "";
  reasonFor = null;
  setDec(id, {hidden:true, reason:reason});
}
function unhide(id){ reasonFor = null; setDec(id,{hidden:false, reason:""}); }
function toggleSave(id){ setDec(id,{saved:!dec(id).saved}); }

function clearHiddenLocal(){
  for(const id of Object.keys(decisions)){
    if(decisions[id] && decisions[id].hidden){ decisions[id].hidden = false; decisions[id].reason = ""; }
  }
}
async function copyText(text){
  try { await navigator.clipboard.writeText(text); return true; }
  catch(e){
    const blob = new Blob([text], {type:"application/json"});
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
    a.download = "not-interested-feedback.json"; a.click();
    return false;
  }
}
async function exportNotInterested(){
  const items = JOBS.filter(j => dec(j.id).hidden).map(j => ({
    title:j.title, company:j.company, location:j.location, region:j.region,
    score:j.score, level:j.level, clusters:j.clusters, url:j.url,
    reason:(dec(j.id).reason || "")
  }));
  if(!items.length){ alert('No "not interested" jobs yet.'); return; }
  const text = JSON.stringify(items, null, 2);
  const copied = await copyText(text);
  if(API){ try { await fetch(API + "/decisions/clear-hidden", {method:"POST"}); } catch(e){} }
  clearHiddenLocal(); save();
  render(); renderStats();
  alert((copied ? "Copied " : "Downloaded ") + items.length + ' "not interested" job(s) and cleared them.');
}
window._act = { apply, toggleApplied, askReason, saveReason, cancelReason, unhide, toggleSave };

// -------- filtering + rendering --------
function filtered(){
  const q = el("q").value.trim().toLowerCase();
  const src = el("source").value;
  const level = el("level").value;
  const minScore = +el("minScore").value;
  const freshOnly = el("freshOnly").checked;
  const showApplied = el("showApplied").checked;
  const showHidden = el("showHidden").checked;
  const savedOnly = el("savedOnly").checked;

  let rows = JOBS.filter(j => {
    const d = dec(j.id);
    if(d.hidden && !showHidden) return false;
    if(d.applied && !showApplied) return false;
    if(savedOnly && !d.saved) return false;
    if(j.score < minScore) return false;
    if(level === "High" && j.level !== "High") return false;
    if(level === "HighMed" && !(j.level === "High" || j.level === "Medium")) return false;
    if(activeRegions.size && !activeRegions.has(j.region)) return false;
    if(src && j.source !== src) return false;
    if(freshOnly && !isFresh(j)) return false;
    if(activeClusters.size && !j.clusters.some(c => activeClusters.has(c))) return false;
    if(q && !(j.title.toLowerCase().includes(q) || j.company.toLowerCase().includes(q))) return false;
    return true;
  });

  const sort = el("sort").value;
  rows.sort((a,b) => {
    if(sort==="date"){ return (Date.parse(b.posted)||0) - (Date.parse(a.posted)||0); }
    if(sort==="company"){ return a.company.localeCompare(b.company); }
    if(sort==="score_asc"){ return a.score - b.score; }
    return b.score - a.score;
  });
  return rows;
}

function card(j){
  const d = dec(j.id);
  const cls = ["card"];
  if(isFresh(j)) cls.push("fresh");
  if(d.applied) cls.push("applied");
  if(d.saved) cls.push("saved");
  const badges = [];
  if(j.level) badges.push(`<span class="badge lvl ${j.level.toLowerCase()}">${j.level} match</span>`);
  if(j.region) badges.push(`<span class="badge region">${esc(j.region)}</span>`);
  if(j.exp !== null && j.exp !== undefined) badges.push(`<span class="badge exp">${j.exp}+ yr exp</span>`);
  if(isFresh(j)) badges.push('<span class="badge new">New</span>');
  if(j.remote) badges.push('<span class="badge remote">Remote</span>');
  if(j.linkOk === false) badges.push('<span class="badge dead">Link?</span>');
  const clusters = j.clusters.map(c => `<span class="cl">${esc(c.replace(/_/g," "))}</span>`).join("");
  const why = j.rationale ? `<div class="why">${esc(j.rationale)}</div>` : "";
  const applyBtn = d.applied
    ? `<button class="btn applied" onclick="_act.toggleApplied('${j.id}')">✓ Applied</button>`
    : `<button class="btn apply" onclick="_act.apply('${j.id}')">Apply ↗</button>`;
  const hideBtn = d.hidden
    ? `<button class="btn" onclick="_act.unhide('${j.id}')">Un-hide</button>`
    : `<button class="btn hide" onclick="_act.askReason('${j.id}')">Not interested</button>`;
  const saveBtn = `<button class="btn save ${d.saved?'on':''}" onclick="_act.toggleSave('${j.id}')">${d.saved?'★ Saved':'☆ Save'}</button>`;
  const actionsHtml = (reasonFor === j.id)
    ? `<div class="reasonbox">
         <textarea id="reason-${j.id}" placeholder="Why not interested? (e.g. requires 5+ yrs, wrong city, sales role)">${esc(d.reason||"")}</textarea>
         <div class="reasonbtns">
           <button class="btn apply" onclick="_act.saveReason('${j.id}')">Save</button>
           <button class="btn" onclick="_act.cancelReason()">Cancel</button>
         </div>
       </div>`
    : `${applyBtn}${saveBtn}${hideBtn}`;
  const reasonNote = (d.hidden && d.reason)
    ? `<div class="reasonnote">Not interested: ${esc(d.reason)}</div>` : "";
  return `<div class="${cls.join(' ')}">
    <div class="scorebox"><div class="num">${j.score}</div><div class="bar"><i style="width:${j.score}%"></i></div><small>/100</small></div>
    <div class="role">
      <a href="${esc(j.url)}" target="_blank" rel="noopener">${esc(j.title)}</a> ${badges.join(" ")}
      <div class="meta">
        <span>${esc(j.company || "—")}</span><span class="dot"></span>
        <span>${esc(j.location || "—")}</span><span class="dot"></span>
        <span>${esc(agoLabel(j))}</span><span class="dot"></span>
        <span>${esc(j.source)}</span>${j.salary?`<span class="dot"></span><span>${esc(j.salary)}</span>`:""}
      </div>
      ${why}
      ${reasonNote}
      <div class="clusters">${clusters}</div>
    </div>
    <div class="actions">${actionsHtml}</div>
  </div>`;
}

function render(){
  const rows = filtered();
  el("list").innerHTML = rows.length ? rows.map(card).join("") :
    '<div class="empty">No jobs match your filters.</div>';
  el("foot").textContent = `Showing ${rows.length} of ${JOBS.length} matches.`;
}

function renderStats(){
  const total = JOBS.length;
  const fresh = JOBS.filter(isFresh).length;
  const applied = JOBS.filter(j => dec(j.id).applied).length;
  const saved = JOBS.filter(j => dec(j.id).saved).length;
  const hidden = JOBS.filter(j => dec(j.id).hidden).length;
  el("stats").innerHTML = [
    ["Total", total], ["New this week", fresh], ["Applied", applied],
    ["Saved", saved], ["Not interested", hidden],
  ].map(([k,v]) => `<div class="stat"><b>${v}</b><span>${k}</span></div>`).join("");
}

renderStats();
render();
</script>
</body>
</html>"""
