// Where the dashboard's data comes from: the live API, or a recorded file
// (`?demo`) for screenshots and the public demo. Everything else in the page
// asks this module and doesn't know which.

import { parseTime } from "./lib.js";

const API = "/api/v1";
export const isDemo = new URLSearchParams(location.search).has("demo");

// The access token lives in this variable only: never in localStorage, where
// any injected script could read it. Coming back later signs in again through
// the refresh cookie, which scripts can't read at all (HttpOnly).
let accessToken = null;

export class SignedOut extends Error {}

/** The server's reason, readable: validation messages lose pydantic's
 * "Value error, " prefix. */
function readDetail(body) {
  const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail;
  return detail?.replace(/(^|; )Value error, /g, "$1");
}

async function call(path, options = {}, retry = true) {
  const response = await fetch(API + path, {
    ...options,
    headers: { ...(options.headers ?? {}), ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}) },
    credentials: "same-origin",
  });
  if (response.status === 401 && retry && (await refresh())) return call(path, options, false);
  if (response.status === 401) throw new SignedOut();
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(readDetail(body) || `The server answered ${response.status}`);
  }
  return response.status === 204 ? null : response.json();
}

/** Sign in again from the refresh cookie, if there is one. */
export async function refresh() {
  if (isDemo) return true;
  const response = await fetch(`${API}/auth/refresh`, { method: "POST", credentials: "same-origin" });
  if (!response.ok) return false;
  accessToken = (await response.json()).access_token;
  return true;
}

export async function signIn(email, password) {
  const response = await fetch(`${API}/auth/login`, {
    method: "POST",
    credentials: "same-origin",
    body: new URLSearchParams({ username: email, password }),
  });
  if (!response.ok) throw new Error("That email and password don't match an account.");
  accessToken = (await response.json()).access_token;
}

export async function signUp(email, password) {
  const response = await fetch(`${API}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(readDetail(body) || "Couldn't create the account.");
  }
  await signIn(email, password);
}

async function postJson(path, body, fallback) {
  const response = await fetch(API + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(readDetail(answer) || fallback);
  return answer;
}

/** Ask for a reset link. The answer is the same whether or not the email has an account. */
export async function askForReset(email) {
  return (await postJson("/auth/password-reset", { email }, "Couldn't send the link. Try again in a minute.")).detail;
}

export async function resetPassword(token, password) {
  await postJson("/auth/password-reset/confirm", { token, password }, "Couldn't change the password.");
}

export async function tokens() {
  if (isDemo) return recorded("tokens"); // made up: see record_demo.py (#202)
  return call("/auth/api-keys");
}

export async function makeToken(body) {
  if (isDemo) throw new Error(DEMO_OFF);
  return call("/auth/api-keys", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function revokeToken(id) {
  if (isDemo) throw new Error(DEMO_OFF);
  return call(`/auth/api-keys/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function signOut() {
  if (!isDemo) await call("/auth/logout", { method: "POST" }, false).catch(() => {});
  accessToken = null;
}

async function recorded(name) {
  const response = await fetch(`demo/${name}.json`);
  return response.json();
}

/** The dashboard for a range, ending now or at `until` (a Date). `key`
 * names the same view in the recorded file, e.g. "24h", "24h-day-3" (three
 * days back) or "24h-before" (the comparison). */
export async function dashboard(range, until = null) {
  if (isDemo) return (await recorded("dashboards"))[range];
  const query = new URLSearchParams({ range });
  if (until) query.set("until", until.toISOString());
  return call(`/dashboard?${query}`);
}

// Whether the server can write AI explanations, as the last incident list said.
let explainer = false;
export const explainerEnabled = () => explainer;

export async function incidents() {
  const list = isDemo ? await recorded("incidents") : await call("/incidents?limit=200");
  explainer = !isDemo && Boolean(list.explainer_enabled);
  return list.data;
}

/** Ask for an incident to be explained (again); the answer comes later. */
export async function explain(incidentId) {
  if (isDemo) throw new Error(DEMO_OFF);
  return call(`/incidents/${encodeURIComponent(incidentId)}/explain`, { method: "POST" });
}

export async function me() {
  if (isDemo) return { email: "demo@pulsecheck.example" };
  return call("/user/me");
}

export async function addSite(name, url) {
  if (isDemo) throw new Error("This is a demo with recorded data: adding sites is off.");
  return call("/websites/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, url }),
  });
}

const DEMO_OFF = "This is a demo with recorded data: changes are off.";

/** A site's failed checks since `after` (a Date), oldest first, at most 100. */
export async function failedChecks(websiteId, after) {
  if (isDemo) {
    const all = (await recorded("failed-checks"))[websiteId] ?? [];
    return { data: all.filter((c) => parseTime(c.timestamp) >= after).slice(0, 100), has_next: false };
  }
  const query = new URLSearchParams({ is_up: "false", after: after.toISOString(), limit: "100" });
  return call(`/websites/${encodeURIComponent(websiteId)}/uptime-logs?${query}`);
}

/** The checks in [start, end) (Dates), oldest first, for a snapshot (#218):
 * every site's, or one site's. The demo keeps the last day's checks only. */
export async function checks(start, end, websiteId = null) {
  if (isDemo) {
    const all = (await recorded("checks")).checks;
    const list = all.filter((c) => {
      const t = parseTime(c.timestamp);
      return t >= start && t < end && (!websiteId || c.website_id === websiteId);
    });
    return { checks: list, truncated: false };
  }
  const query = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
  if (websiteId) query.set("website_id", websiteId);
  return call(`/checks?${query}`);
}

/** Change a site: { name }, { is_active }, { ssl_check_enabled }. */
export async function updateSite(websiteId, changes) {
  if (isDemo) throw new Error(DEMO_OFF);
  return call(`/websites/${encodeURIComponent(websiteId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
}

export async function deleteSite(websiteId) {
  if (isDemo) throw new Error(DEMO_OFF);
  return call(`/websites/${encodeURIComponent(websiteId)}`, { method: "DELETE" });
}

export async function preferences() {
  if (isDemo) return recorded("preferences");
  return call("/notification-preferences");
}

export async function savePreferences(body) {
  if (isDemo) throw new Error(DEMO_OFF);
  return call("/notification-preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Set the Slack webhook, or clear it with an empty string. */
export async function saveSlackWebhook(url) {
  if (isDemo) throw new Error(DEMO_OFF);
  return call("/user/me", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slack_webhook: url }),
  });
}
