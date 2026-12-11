"use strict";

globalThis.JobTrackerSync = (() => {
  const repository = "RakMan09/bubuu-job-tracker-data";
  const api = `https://api.github.com/repos/${repository}`;
  const path = `${api}/contents/tracker.json`;
  const collections = ["jobs", "posts", "followups", "settings"];
  const empty = () => ({version: 1, jobs: {}, posts: {}, followups: {}, settings: {}});
  const keyPattern = /^[a-z0-9][a-z0-9:_-]{0,159}$/i;
  const fieldPattern = /^[a-z][a-zA-Z0-9]{0,60}$/;
  const tokenPattern = /^github_pat_[A-Za-z0-9_]+$/;

  function patch(collection, id, values, stamp = new Date().toISOString()) {
    if (!collections.includes(collection) || !keyPattern.test(id)) throw Error("Invalid tracker item.");
    const fields = {};
    for (const [name, value] of Object.entries(values)) {
      if (!fieldPattern.test(name) || Object.hasOwn(Object.prototype, name)) throw Error("Invalid tracker field.");
      fields[name] = {value, stamp};
    }
    return {collection, id, fields};
  }

  function compact(operations) {
    const unique = new Map();
    for (const operation of operations) {
      const key = `${operation.collection}/${operation.id}`;
      const merged = unique.get(key) ?? {...operation, fields: {}};
      for (const [name, field] of Object.entries(operation.fields)) {
        if (!merged.fields[name] || field.stamp >= merged.fields[name].stamp) merged.fields[name] = field;
      }
      unique.set(key, merged);
    }
    return Array.from(unique.values());
  }

  function apply(state, operations) {
    const next = {...state};
    for (const {collection, id, fields} of compact(operations)) {
      if (!collections.includes(collection) || !keyPattern.test(id)) continue;
      if (next[collection] === state[collection]) next[collection] = {...state[collection]};
      const previous = Object.hasOwn(next[collection], id) ? next[collection][id] : {};
      const record = {...previous, _clock: {...previous._clock}};
      for (const [name, field] of Object.entries(fields)) {
        if (!fieldPattern.test(name) || Object.hasOwn(Object.prototype, name)) continue;
        if (!record._clock[name] || field.stamp >= record._clock[name]) {
          record[name] = field.value;
          record._clock[name] = field.stamp;
        }
      }
      next[collection][id] = record;
    }
    return next;
  }

  function headers(token) {
    if (!tokenPattern.test(token ?? "")) throw Error("Enter a fine-grained GitHub token in Settings.");
    return {Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28"};
  }

  function responseError(response) {
    if ([401, 403, 404].includes(response.status)) {
      return Error(`GitHub HTTP ${response.status}. Check the token, private repository access, and Contents permission.`);
    }
    return Error(`GitHub sync failed (HTTP ${response.status}). Pending changes are kept locally.`);
  }

  function request(url, options) {
    return fetch(url, {...options, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(12000)});
  }

  function decode(content) {
    return new TextDecoder().decode(Uint8Array.from(atob(content), c => c.charCodeAt(0)));
  }

  function encode(content) {
    const bytes = new TextEncoder().encode(content);
    if (bytes.length > 950000) throw Error("The tracker has reached its size limit. Export it before clearing old entries.");
    let string = "";
    for (const byte of bytes) string += String.fromCharCode(byte);
    return btoa(string);
  }

  async function read(token) {
    // Verify visibility on every sync before accessing any private data.
    const auth = headers(token);
    const metadata = await request(api, {headers: auth});
    if (!metadata.ok) throw responseError(metadata);
    if ((await metadata.json()).private !== true) throw Error("Tracker sync requires its private GitHub repository.");
    const response = await request(path, {headers: auth});
    if (!response.ok) throw responseError(response);
    const file = await response.json();
    if (file.encoding !== "base64" || typeof file.sha !== "string" || file.size > 950000) {
      throw Error("GitHub returned an unreadable tracker file.");
    }
    const data = JSON.parse(decode(file.content));
    if (data.version !== 1 || collections.some(name => !data[name] || typeof data[name] !== "object" || Array.isArray(data[name]))) {
      throw Error("The tracker file has an unsupported format.");
    }
    return {data, sha: file.sha};
  }

  async function sync(token, operations) {
    for (let attempt = 0; attempt < 3; attempt++) {
      const {data, sha} = await read(token);
      if (!operations.length) return data;
      const next = apply(data, operations);
      if (JSON.stringify(next) === JSON.stringify(data)) return data;
      const response = await request(path, {method: "PUT",
        headers: {...headers(token), "Content-Type": "application/json"},
        body: JSON.stringify({message: "Sync private tracker", sha, content: encode(JSON.stringify(next) + "\n")})});
      if (response.ok) return next;
      if (response.status !== 409) throw responseError(response);
    }
    throw Error("Another device is syncing. Your changes will be retried.");
  }

  return {repository, empty, patch, compact, apply, read, sync, validToken: token => tokenPattern.test(token ?? "")};
})();
