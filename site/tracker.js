"use strict";

globalThis.JobTracker = (() => {
  const service = JobTrackerSync;
  const id = name => document.getElementById(name);
  const queueKey = "job-tracker-pending-v1";
  const tokenKey = "job-tracker-token-v1";
  const statuses = {pending: "Pending", interested: "Interested", applied: "Applied", skipped: "Not interested"};
  const settingsFields = {minimumTakeHome: 35000, sixDayMinimumTakeHome: 50000, targetPay: 40000, syncMinutes: 15};
  let remote = service.empty();
  let view = remote;
  let catalog = {};
  let activeJobs = new Set();
  let editedJob;
  let jobBeforeEdit;
  let editedFollowup;
  let timer;
  let syncing = false;
  let lastRequest = 0;
  let lastStamp = 0;
  const token = () => sessionStorage.getItem(tokenKey);
  const pending = () => JSON.parse(localStorage.getItem(queueKey) || "[]");
  const say = message => { id("sync-status").textContent = message; };
  const status = job => view.jobs[jobKey(job)]?.status || "pending";
  const normal = text => (text || "").trim().toLowerCase().replace(/\s+/g, " ");

  function jobKey(job) {
    const identity = [job.company, job.title, job.region].map(normal);
    if (!identity[0] || !identity[1]) identity.push(job.url);
    const bytes = new TextEncoder().encode(JSON.stringify(identity));
    let left = 2166136261;
    let right = 5381;
    for (const byte of bytes) {
      left = Math.imul(left ^ byte, 16777619);
      right = Math.imul(right, 33) ^ byte;
    }
    return `job:${(left >>> 0).toString(16)}:${(right >>> 0).toString(16)}`;
  }

  function element(tag, text, cls) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  function link(text, value) {
    const anchor = element("a", text);
    try {
      const url = new URL(value);
      if (!["https:", "http:", "mailto:"].includes(url.protocol)) return null;
      anchor.href = url.href;
    } catch {
      return null;
    }
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    return anchor;
  }

  function button(text, click) {
    const node = element("button", text);
    node.type = "button";
    node.addEventListener("click", click);
    return node;
  }

  function schedule() {
    if (timer || !token() || !pending().length) return;
    const delay = (view.settings.search?.syncMinutes || settingsFields.syncMinutes) * 60000;
    timer = setTimeout(() => { timer = null; synchronize(); }, delay);
  }

  function updateView() {
    view = service.apply(remote, pending());
    renderTracker();
    document.dispatchEvent(new Event("tracker:change"));
  }

  function save(collection, key, values, immediate = false) {
    return saveBatch(collection, [[key, values]], immediate);
  }

  function saveBatch(collection, entries, immediate = false) {
    try {
      lastStamp = Math.max(Date.now(), lastStamp + 1);
      const stamp = new Date(lastStamp).toISOString();
      const operations = entries.map(([key, values]) => service.patch(collection, key, values, stamp));
      localStorage.setItem(queueKey, JSON.stringify(service.compact([...pending(), ...operations])));
    } catch {
      say("This browser could not save the change. Check browser storage and try again.");
      return false;
    }
    updateView();
    say(token() ? "Changes saved on this device and queued for GitHub." : "Changes saved on this device. Connect in Settings to sync.");
    if (immediate && token()) synchronize();
    else schedule();
    return true;
  }

  async function synchronize() {
    const credential = token();
    if (!credential || syncing) {
      if (!credential) say("Connect in Settings to sync your private tracker.");
      return;
    }
    clearTimeout(timer);
    timer = null;
    syncing = true;
    lastRequest = Date.now();
    const operations = pending();
    say("Syncing private tracker…");
    try {
      const result = await service.sync(credential, operations);
      if (token() !== credential) return;
      remote = result;
      const sent = new Map(operations.map(op => [`${op.collection}/${op.id}`, op.fields]));
      const unsent = pending().map(op => {
        const fields = sent.get(`${op.collection}/${op.id}`);
        return {...op, fields: Object.fromEntries(Object.entries(op.fields)
          .filter(([name, field]) => fields?.[name]?.stamp !== field.stamp))};
      }).filter(op => Object.keys(op.fields).length);
      if (unsent.length) localStorage.setItem(queueKey, JSON.stringify(unsent));
      else localStorage.removeItem(queueKey);
      updateView();
      say(unsent.length ? "More changes are queued." : "Private tracker synced.");
    } catch (error) {
      if (token() === credential) say(error.message);
    } finally {
      syncing = false;
      schedule();
      if (token() && token() !== credential) synchronize();
    }
  }

  function jobButton(job) {
    const control = button(statuses[status(job)], () => editJob(job));
    control.className = "track-job";
    control.setAttribute("aria-label", `Edit status and notes for ${job.title}, currently ${statuses[status(job)]}`);
    return control;
  }

  function matchesStatus(job, selected) {
    return selected === "all" || (selected === "active" ? status(job) !== "skipped" : status(job) === selected);
  }

  function pay(job) {
    return job.pay?.min ?? job.pay?.max ?? job.monthlyPay ?? null;
  }

  function score(job) {
    let penalty = 0;
    for (const feedback of feedbackByFamily.get(job.role_family) || []) {
      const sameCompany = normal(job.company) && normal(job.company) === normal(feedback.company);
      const sameRole = normal(job.role) === normal(feedback.role);
      const match = {
        pay: pay(job) !== null && feedback.monthlyPay !== null && pay(job) <= feedback.monthlyPay,
        schedule: job.working_days && job.working_days === feedback.workDays,
        location: job.region && job.region === feedback.region,
        experience: job.experience_band !== "unknown" && job.experience_band === feedback.experienceBand,
        role: sameRole,
        "": sameRole && sameCompany && Boolean(feedback.reason),
      }[feedback.reasonKind || ""];
      if (match) penalty = Math.min(12, penalty + 4);
    }
    return Math.max(0, (job.score || 0) - penalty);
  }

  const feedbackByFamily = new Map();
  const jobForm = id("job-tracker-form");
  function editJob(job) {
    editedJob = job;
    const previous = view.jobs[jobKey(job)] || {};
    jobBeforeEdit = previous;
    id("job-tracker-title").textContent = job.title;
    for (const name of ["status", "notes", "reasonKind", "reason"]) {
      jobForm.elements[name].value = previous[name] || (name === "status" ? "pending" : "");
    }
    id("job-feedback-fields").hidden = jobForm.elements.status.value !== "skipped";
    id("job-tracker-dialog").showModal();
  }
  jobForm.elements.status.addEventListener("change", () => {
    id("job-feedback-fields").hidden = jobForm.elements.status.value !== "skipped";
  });
  id("cancel-job-edit").addEventListener("click", () => id("job-tracker-dialog").close());
  jobForm.addEventListener("submit", event => {
    event.preventDefault();
    const job = editedJob;
    const fields = Object.fromEntries(new FormData(jobForm));
    if (fields.status !== "skipped") Object.assign(fields, {reason: "", reasonKind: ""});
    const changed = Object.fromEntries(Object.entries(fields).filter(([name, value]) =>
      value !== (jobBeforeEdit[name] || (name === "status" ? "pending" : ""))));
    const record = {title: job.title, company: job.company || "", url: job.url || "",
      role: job.role || "", roleFamily: job.role_family || "", region: job.region || "",
      monthlyPay: pay(job), workDays: job.working_days ?? null, experienceBand: job.experience_band || "",
      ...changed};
    if (save("jobs", jobKey(job), record)) id("job-tracker-dialog").close();
  });

  const followForm = id("followup-form");
  const dateText = value => new Date(value).toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});
  const localDate = value => {
    const date = new Date(value);
    return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  };
  const nextDate = entry => entry.next || entry.first;
  const remaining = entry => entry.count - (entry.completed || 0);
  const tomorrow = now => new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime();

  function resetFollowup() {
    followForm.reset();
    followForm.elements.first.value = localDate(Date.now() + 3600000);
    editedFollowup = null;
    id("cancel-followup").hidden = true;
  }

  function editFollowup(data, key) {
    resetFollowup();
    editedFollowup = key;
    for (const name of ["person", "company", "reason", "message", "link", "email", "days", "count"]) {
      if (data[name] != null) followForm.elements[name].value = data[name];
    }
    if (nextDate(data)) followForm.elements.first.value = localDate(nextDate(data));
    id("cancel-followup").hidden = !key;
    location.hash = "followups";
    showRoute();
    followForm.elements.person.focus();
  }

  id("cancel-followup").addEventListener("click", resetFollowup);
  followForm.addEventListener("submit", event => {
    event.preventDefault();
    const input = Object.fromEntries(new FormData(followForm));
    const date = new Date(input.first);
    if (!Number.isFinite(date.getTime())) return;
    const old = view.followups[editedFollowup];
    const next = date.toISOString();
    const completed = Math.min(old?.completed || 0, Number(input.count));
    if (save("followups", editedFollowup || crypto.randomUUID(), {
      ...input, first: old?.first || next, next, days: Number(input.days), count: Number(input.count), completed, deleted: false,
    }, true)) resetFollowup();
  });

  function complete(key, entry) {
    const next = new Date(nextDate(entry));
    next.setDate(next.getDate() + entry.days);
    save("followups", key, {completed: (entry.completed || 0) + 1, next: next.toISOString()}, true);
  }

  function followCard(key, entry, short = false) {
    const card = element("article", "", short ? "" : "tracker-card");
    card.append(element("h3", [entry.person, entry.company].filter(Boolean).join(" · ")));
    const due = nextDate(entry);
    const timing = remaining(entry) > 0
      ? `${new Date(due) < new Date() ? "Due" : "Next"} ${dateText(due)} · ${remaining(entry)} remaining` : "Completed";
    card.append(element("p", entry.reason), element("p", timing));
    if (entry.message) card.append(element("p", entry.message, "tracker-note"));
    const actions = element("div", "", "tracker-actions");
    const contact = link("Open contact link", entry.link);
    if (contact) actions.append(contact);
    if (entry.email) actions.append(link("Email contact", `mailto:${entry.email}`));
    if (remaining(entry) > 0) actions.append(button("Mark reminder done", () => complete(key, entry)));
    if (!short) actions.append(button("Edit", () => editFollowup(entry, key)),
      button("Remove", () => save("followups", key, {deleted: true}, true)));
    card.append(actions);
    return card;
  }

  function postCard(key, post) {
    const card = element("article", "", "tracker-card");
    card.append(element("h3", post.author || "LinkedIn post"));
    if (post.company) card.append(element("p", post.company));
    if (post.excerpt) card.append(element("p", post.excerpt, "tracker-note"));
    const actions = element("div", "", "tracker-actions");
    const original = link("Open post", post.url);
    const person = link("Open profile", post.authorUrl);
    if (original) actions.append(original);
    if (person) actions.append(person);
    actions.append(button("Add follow-up", () => editFollowup({person: post.author, company: post.company,
      reason: "Reach out about a saved LinkedIn post", link: post.authorUrl || post.url, message: post.excerpt})),
    button("Remove", () => save("posts", key, {deleted: true}, true)));
    card.append(actions);
    return card;
  }

  const settings = id("search-settings");
  function populateSettings() {
    const saved = view.settings.search || {};
    const defaults = {...settingsFields, minimumTakeHome: catalog.minimum_take_home ?? settingsFields.minimumTakeHome,
      sixDayMinimumTakeHome: catalog.six_day_minimum_take_home ?? settingsFields.sixDayMinimumTakeHome,
      targetPay: catalog.score_target_pay ?? settingsFields.targetPay,
      titles: Object.values(catalog.role_families || {}).flat()};
    for (const [name, fallback] of Object.entries(defaults)) {
      const value = saved[name] ?? fallback;
      settings.elements[name].value = name === "titles" ? value.join("\n") : value;
    }
  }

  settings.addEventListener("input", () => { settings.dataset.dirty = "true"; });
  settings.addEventListener("submit", event => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(settings));
    const titles = [...new Map(fields.titles.split("\n").map(title => title.trim())
      .filter(Boolean).map(title => [title.toLowerCase(), title])).values()];
    if (!titles.length || titles.length > 40 || titles.some(title => title.length > 90)) {
      say("Enter 1–40 titles, each no longer than 90 characters.");
      return;
    }
    const values = Object.fromEntries(Object.keys(settingsFields).map(name => [name, Number(fields[name])]));
    if (values.sixDayMinimumTakeHome < values.minimumTakeHome) {
      say("The six-day minimum must be at least the general take-home minimum.");
      return;
    }
    if (save("settings", "search", {...values, titles}, true)) delete settings.dataset.dirty;
  });

  function renderTracker() {
    feedbackByFamily.clear();
    for (const entry of Object.values(view.jobs)) {
      if (entry.status !== "skipped" || !entry.roleFamily || (!entry.reasonKind && !entry.reason)) continue;
      const matches = feedbackByFamily.get(entry.roleFamily) || [];
      matches.push(entry);
      feedbackByFamily.set(entry.roleFamily, matches);
    }
    const posts = Object.entries(view.posts).filter(([, post]) => !post.deleted)
      .sort((a, b) => (b[1].savedAt || "").localeCompare(a[1].savedAt || ""));
    const follows = Object.entries(view.followups).filter(([, entry]) => !entry.deleted)
      .sort((a, b) => new Date(nextDate(a[1])) - new Date(nextDate(b[1])));
    if (id("panel-posts").hidden === false) {
      id("saved-posts").replaceChildren(...(posts.length ? posts.map(([key, post]) => postCard(key, post))
        : [element("p", "No saved posts to show.")]));
    }
    if (id("panel-followups").hidden === false) {
      id("followup-list").replaceChildren(...(follows.length ? follows.map(([key, entry]) => followCard(key, entry))
        : [element("p", "No follow-ups yet.")]));
    }
    const today = follows.filter(([, entry]) => remaining(entry) > 0 && new Date(nextDate(entry)).getTime() < tomorrow(new Date()));
    const reminders = id("due-reminders");
    reminders.hidden = today.length === 0;
    reminders.replaceChildren(...(today.length ? [element("h2", "Today and overdue"),
      ...today.map(([key, entry]) => followCard(key, entry, true))] : []));
    const history = Object.entries(view.jobs).filter(([key, entry]) => entry.title && !activeJobs.has(key));
    id("tracked-history").hidden = history.length === 0;
    id("tracked-list").replaceChildren(...history.map(([, entry]) => {
      const card = element("article", "", "tracker-card");
      card.append(element("h3", [entry.title, entry.company].filter(Boolean).join(" · ")));
      const original = link("View job", entry.url);
      if (original) card.append(original, document.createTextNode(" "));
      card.append(jobButton({...entry, role_family: entry.roleFamily, experience_band: entry.experienceBand, working_days: entry.workDays}));
      if (entry.notes) card.append(element("p", entry.notes, "tracker-note"));
      if (entry.reason) card.append(element("p", entry.reason, "tracker-note"));
      return card;
    }));
    if (!settings.dataset.dirty) populateSettings();
  }

  function showRoute() {
    const panels = ["jobs", "review", "posts", "followups", "settings"];
    const requested = location.hash.slice(1);
    const active = panels.includes(requested) ? requested : "jobs";
    for (const panel of panels) {
      id(`panel-${panel}`).hidden = panel !== active;
      document.querySelector(`.tracker-nav a[href="#${panel}"]`).setAttribute("aria-current", panel === active ? "page" : "false");
    }
    renderTracker();
  }

  id("connect-tracker").addEventListener("submit", event => {
    event.preventDefault();
    const input = event.currentTarget.elements.token;
    const candidate = input.value.trim();
    if (!service.validToken(candidate)) return say("Enter a fine-grained GitHub token.");
    if (syncing) return;
    sessionStorage.setItem(tokenKey, candidate);
    input.value = "";
    synchronize();
  });
  id("sync-now").addEventListener("click", synchronize);
  id("disconnect-tracker").addEventListener("click", () => {
    sessionStorage.removeItem(tokenKey);
    remote = service.empty();
    clearTimeout(timer);
    timer = null;
    updateView();
    say("Disconnected from GitHub. Pending changes remain on this device.");
  });
  window.addEventListener("hashchange", showRoute);
  window.addEventListener("focus", () => {
    renderTracker();
    if (token() && Date.now() - lastRequest >= 60000) synchronize();
  });
  window.addEventListener("storage", event => {
    if (event.key !== queueKey) return;
    updateView();
    schedule();
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      renderTracker();
      if (token() && Date.now() - lastRequest >= 60000) synchronize();
    }
  });
  window.addEventListener("online", () => { if (token()) synchronize(); });
  resetFollowup();
  updateView();
  showRoute();
  say(token() ? "Connecting to private tracker…" : "Connect in Settings to sync your private tracker.");
  if (token()) synchronize();

  return {jobButton, matchesStatus, score, jobKey, jobRecord: job => view.jobs[jobKey(job)] || {},
    saveReview: entries => saveBatch("jobs", entries, true),
    setCatalog(snapshot) {
    catalog = snapshot;
    activeJobs = new Set(snapshot.jobs.map(jobKey));
    renderTracker();
  }};
})();
