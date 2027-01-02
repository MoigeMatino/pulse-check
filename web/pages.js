// The pages beyond the overview: one site, incidents, alert settings, access tokens.
// Each render takes what app.js loaded; every server value is escaped.

import * as data from "./data.js";
import {
  alertLine, escapeHtml as e, explanationView, formatDuration, formatMs, formatPercent, INCIDENT_STATE_WORDS,
  incidentTimeline, mcpCommand, parseTime, preferencesBody, refusingNote, renewalLines, siteHover, siteSnapshot, sortIncidents, statusPill, tokenLine, visibleTokens,
  when,
} from "./lib.js";
import { $, avatar, drawPhases, RANGE_WORDS, setHover, siteColor, statusBadge } from "./ui.js";
import { openSnapshot, siteBody } from "./snapshot.js";

/** The error, with its HTTP status unless the error already says it. */
function errorText(message, code) {
  const text = message ?? "Failed";
  return code && !String(text).includes(String(code)) ? `${text} (HTTP ${code})` : text;
}

// An incident's state, as the status a site in that state would have.
const STATE_STATUS = { open: "down", recovering: "recovering", resolved: "paused" };

function incidentTitle(incident) {
  return incident.kind === "ssl" ? `${incident.website_name}: certificate not valid` : `${incident.website_name} stopped answering`;
}

/** One incident: what happened, its timeline and the alerts it sent. */
/** The AI explanation, when there is one or one can be asked for. */
function explanationBlock(incident) {
  const view = explanationView(incident.explanation, data.explainerEnabled());
  if (!view) return "";
  const button = view.action
    ? `<button class="ghost small" type="button" data-explain="${e(incident.id)}">${e(view.action)}</button>` : "";
  if (view.state !== "done") {
    return `<div class="explain">${view.text ? `<p class="muted small">${e(view.text)}</p>` : ""}${button}</div>`;
  }
  const checks = view.checks.map((c) => `<li>${e(c)}</li>`).join("");
  const cited = view.cited.map((c) => `<li><span class="num">${e(c.id)}</span> ${e(c.text)}</li>`).join("");
  return `<div class="explain">
    <h3>Likely cause</h3>
    <p class="explain-cause">${e(view.cause)}</p>
    <p class="small">${e(view.happened)}</p>
    ${checks ? `<p class="small"><b>Check first</b></p><ul class="small">${checks}</ul>` : ""}
    <p class="muted small">${e(view.sure)} · written by Claude from the checks below</p>
    <details class="small"><summary>The checks it relied on</summary><ul class="cited">${cited}</ul></details>
    ${button}
  </div>`;
}

function incidentCard(incident, now, { linkSite = true } = {}) {
  const site = { id: incident.website_id, name: incident.website_name };
  const error = incident.last_error ? e(errorText(incident.last_error, incident.last_status_code)) : "";
  const steps = incidentTimeline(incident, now)
    .map((s) => `<li><span class="num">${e(s.when)}</span> ${e(s.text)}</li>`).join("");
  const alerts = incident.alerts?.length
    ? `<ul class="alerts">${incident.alerts.map((a) => `<li class="alert-${e(a.status)}">${e(alertLine(a, now))}</li>`).join("")}</ul>`
    : `<p class="muted small">No alerts: ${incident.kind === "ssl" ? "none were due" : "it ended before your wait ran out, or alerts are off"}.</p>`;
  return `<article class="incident">
    <div class="card-head">${avatar(site, 40)}<div>
      <div class="card-name">${e(incidentTitle(incident))}</div>
      ${statusBadge(STATE_STATUS[incident.state] ?? "paused", incident.ended_by === "checks_stopped" ? "Ended" : INCIDENT_STATE_WORDS[incident.state] ?? incident.state)}
      <span class="muted small num">${e(formatDuration(incident.duration_seconds))}${incident.kind !== "ssl" ? ` · ${incident.failed_checks} failed checks` : ""}</span>
    </div></div>
    ${error ? `<p class="incident-error">${error}</p>` : ""}
    ${explanationBlock(incident)}
    <div class="incident-body">
      <div><h3>What happened</h3><ol class="timeline">${steps}</ol></div>
      <div><h3>Alerts</h3>${alerts}</div>
    </div>
    ${linkSite ? `<a class="small" href="#/sites/${encodeURIComponent(incident.website_id)}">Open ${e(incident.website_name)}</a>` : ""}
  </article>`;
}

// --- One site -------------------------------------------------------------------

export function renderSite({ loaded, route, view }) {
  const { main, incidents, failures, now } = loaded;
  const site = main.sites.find((s) => s.id === route.id);
  $("site-missing").hidden = Boolean(site);
  $("site-content").hidden = !site;
  if (!site) return;

  const paused = site.status === "paused";
  $("site-head").innerHTML = `${avatar(site, 52)}<div>
      <h1 id="site-title">${e(site.name)}</h1>
      ${statusBadge(site.status, statusPill(site, now))}
      <a class="muted small site-url" href="${e(site.url)}" rel="noopener noreferrer" target="_blank">${e(site.url)}</a>
    </div>`;
  $("site-refusing").hidden = site.status !== "refusing";
  $("site-refusing").textContent = site.status === "refusing" ? refusingNote(site) : "";
  $("site-pause").textContent = paused ? "Resume checks" : "Pause checks";
  $("site-ssl").textContent = site.certificate.check_enabled === false ? "Check certificate" : "Stop certificate checks";

  const c = site.certificate;
  const cert = c.valid === false ? `invalid${c.error ? `: ${e(c.error)}` : ""}`
    : c.days_left != null ? `${c.days_left} days left` : "not checked yet";
  $("site-stats").innerHTML = [
    ["Uptime", formatPercent(site.uptime_percent)],
    ["Typical answer", formatMs(site.response_ms_p50)],
    ["Slow answer (95%)", formatMs(site.response_ms_p95)],
    ["Checks", site.checks.toLocaleString()],
    ["Certificate", cert],
  ].map(([k, v]) => `<div class="stat"><div class="muted small">${k}</div><div class="stat-value num">${v}</div></div>`).join("");

  for (const button of document.querySelectorAll("#site-views button")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  $("site-scope").textContent = RANGE_WORDS[view];
  // One graph (#203): the response time, split into where it went. A click
  // opens that time's snapshot, every check one by one (#218).
  const area = $("site-chart-area"), seconds = main.bucket_seconds, color = siteColor(site);
  const pick = (index) => openSnapshot({
    area, count: site.series.length, index, render: (m) => siteBody(m, color),
    load: async (i) => {
      const point = site.series[i], from = parseTime(point.start), to = new Date(+from + seconds * 1000);
      const found = await data.checks(from, to, site.id);
      return siteSnapshot({ point, seconds, view, checks: found.checks, truncated: found.truncated });
    },
  });
  drawPhases(
    { svg: $("site-chart"), yLabels: $("site-y"), xLabels: $("site-x"), legend: $("site-legend"), strip: $("site-checks") },
    { series: site.series, start: main.start, end: main.end, view, color, pick,
      label: `${site.name}: response time and where it went, ${RANGE_WORDS[view]}` }
  );
  setHover(area, site.series.length, (i) => siteHover(site.series[i], seconds, view), pick);

  const list = (failures?.data ?? []).slice().reverse();
  $("site-failures").innerHTML = list.length
    ? `${list.map((f) => `<div class="row"><span class="num muted">${e(when(f.timestamp, now))}</span>
        <span>${e(errorText(f.error_message, f.status_code))}</span></div>`).join("")}
       ${failures.has_next ? `<p class="muted small">Showing the first 100.</p>` : ""}`
    : `<p class="calm">No failed checks in ${RANGE_WORDS[view]}.</p>`;

  // Certificate renewals (#192): the watch in words, then each renewal.
  const renewal = site.certificate.renewal;
  // The section shows for any https site, so its checks can be turned back on here.
  const https = site.url.startsWith("https:");
  const checking = https && site.certificate.check_enabled !== false;
  $("site-renewals-section").hidden = !https;
  $("site-renewals").hidden = !checking;
  if (https && !checking) $("site-renewal-watch").textContent = "Certificate checks are off for this site.";
  if (checking) {
    const lines = renewalLines(renewal);
    const count = renewal?.renewals?.length ?? 0;
    $("site-renewal-watch").textContent = {
      late: `Usually renews with about ${renewal.usual_days_left} days left; it's ${renewal.late_by_days} days past that. Check its automatic renewal.`,
      on_track: `Usually renews with about ${renewal.usual_days_left} days left. On track.`,
      learning: `Still learning when it renews: PulseCheck has seen ${count === 1 ? "one renewal" : count ? `${count} renewals` : "no renewals yet"}, and needs two.`,
    }[renewal?.state] ?? "Renewals show here once its certificate has been checked for a while.";
    $("site-renewals").innerHTML = lines.length
      ? lines.map((line) => `<div class="row"><span>${e(line)}</span></div>`).join("")
      : `<p class="calm">No renewals seen yet.</p>`;
  }

  const own = sortIncidents(incidents.filter((i) => i.website_id === site.id)).slice(0, 10);
  $("site-incidents").innerHTML = own.length
    ? own.map((i) => incidentCard(i, now, { linkSite: false })).join("")
    : `<p class="calm">No incidents yet.</p>`;
}

export function setupSite({ getSite, reload, navigate }) {
  const fail = (error) => ($("site-error").textContent = error.message);
  const act = async (changes) => {
    $("site-error").textContent = "";
    try {
      await data.updateSite(getSite().id, changes);
      await reload();
    } catch (error) {
      fail(error);
    }
  };
  $("site-pause").addEventListener("click", () => act({ is_active: getSite().status === "paused" }));
  $("site-ssl").addEventListener("click", () => act({ ssl_check_enabled: getSite().certificate.check_enabled === false }));
  $("site-rename").addEventListener("click", () => {
    $("rename-form").name.value = getSite().name;
    $("rename-error").textContent = "";
    $("rename-dialog").showModal();
  });
  $("rename-cancel").addEventListener("click", () => $("rename-dialog").close());
  $("rename-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = event.target.name.value.trim();
    if (!name) return ($("rename-error").textContent = "A site needs a name.");
    try {
      await data.updateSite(getSite().id, { name });
      $("rename-dialog").close();
      await reload();
    } catch (error) {
      $("rename-error").textContent = error.message;
    }
  });
  $("site-delete").addEventListener("click", () => {
    $("delete-name").textContent = getSite().name;
    $("delete-error").textContent = "";
    $("delete-dialog").showModal();
  });
  $("delete-cancel").addEventListener("click", () => $("delete-dialog").close());
  $("delete-confirm").addEventListener("click", async () => {
    try {
      await data.deleteSite(getSite().id);
      $("delete-dialog").close();
      navigate("#/");
    } catch (error) {
      $("delete-error").textContent = error.message;
    }
  });
}

// --- Incidents --------------------------------------------------------------------

export function renderIncidents({ loaded, filter }) {
  const { incidents, now } = loaded;
  for (const button of document.querySelectorAll("#incident-filter button")) {
    button.setAttribute("aria-pressed", String(button.dataset.filter === filter));
  }
  const ongoing = incidents.filter((i) => i.state !== "resolved");
  const shown = sortIncidents(filter === "ongoing" ? ongoing : incidents);
  $("incidents-scope").textContent = `${ongoing.length} ongoing · ${incidents.length} in all`;
  $("incident-list").innerHTML = shown.length
    ? shown.map((i) => incidentCard(i, now)).join("")
    : `<p class="calm">${filter === "ongoing" ? "Nothing ongoing. Every site is answering." : "No incidents yet."}</p>`;
}

// --- Alert settings -----------------------------------------------------------------

export function renderAlerts({ loaded, prefs }) {
  const form = $("prefs-form");
  form.email_enabled.checked = prefs.email.enabled;
  form.email_threshold.value = prefs.email.threshold_minutes;
  form.slack_enabled.checked = prefs.slack.enabled;
  form.slack_threshold.value = prefs.slack.threshold_minutes;
  form.slack_webhook.value = "";
  $("prefs-email").textContent = loaded.me.email;
  $("webhook-state").textContent = prefs.slack_webhook_set
    ? "A webhook is set. Paste a new one to replace it."
    : "No webhook yet: Slack alerts start once one is set.";
  $("webhook-remove").hidden = !prefs.slack_webhook_set;
  $("prefs-error").textContent = "";
  $("prefs-saved").textContent = data.isDemo ? "This is a demo with recorded data: changes are off." : "";
}

export function setupAlerts({ reloadPrefs }) {
  const form = $("prefs-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    $("prefs-error").textContent = "";
    $("prefs-saved").textContent = "";
    const { body, error } = preferencesBody({
      email_enabled: form.email_enabled.checked,
      email_threshold: form.email_threshold.value,
      slack_enabled: form.slack_enabled.checked,
      slack_threshold: form.slack_threshold.value,
    });
    if (error) return ($("prefs-error").textContent = error);
    try {
      const webhook = form.slack_webhook.value.trim();
      if (webhook) await data.saveSlackWebhook(webhook);
      await data.savePreferences(body);
      await reloadPrefs();
      $("prefs-saved").textContent = "Saved.";
    } catch (failure) {
      $("prefs-error").textContent = failure.message;
    }
  });
  $("webhook-remove").addEventListener("click", async () => {
    $("prefs-error").textContent = "";
    try {
      await data.saveSlackWebhook("");
      await reloadPrefs();
      $("prefs-saved").textContent = "Webhook removed: Slack alerts are off until a new one is set.";
    } catch (failure) {
      $("prefs-error").textContent = failure.message;
    }
  });
}

// --- Explanations ---------------------------------------------------------------------

/** "Explain again" on any incident card, wherever the card is drawn. */
export function setupExplain({ reload }) {
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-explain]");
    if (!button) return;
    button.disabled = true;
    try {
      await data.explain(button.dataset.explain);
      await reload();
    } catch (error) {
      button.disabled = false;
      button.insertAdjacentHTML("afterend", `<p class="error small">${e(error.message)}</p>`);
    }
  });
}

// --- Access tokens --------------------------------------------------------------------

/** Forget a new token once the person has moved on: it's shown once. */
export function clearNewToken() {
  $("token-new").hidden = true;
  $("token-value").textContent = "";
  $("token-command").textContent = "";
}

export function renderTokens({ tokens, now }) {
  const list = $("token-list");
  list.replaceChildren();
  const shown = visibleTokens(tokens, now);
  for (const token of shown) {
    const item = document.createElement("li");
    const expired = token.expires_at && parseTime(token.expires_at) <= now;
    if (expired) item.classList.add("expired");
    const words = document.createElement("div");
    const name = document.createElement("div");
    name.className = "name";
    name.textContent = token.name;
    const meta = document.createElement("p");
    meta.className = "meta";
    meta.textContent = tokenLine(token, now);
    words.append(name, meta);
    const revoke = document.createElement("button");
    revoke.type = "button";
    revoke.className = "ghost";
    revoke.textContent = "Revoke";
    revoke.dataset.revoke = token.id;
    revoke.dataset.name = token.name;
    revoke.setAttribute("aria-label", `Revoke ${token.name}`);
    item.append(words, revoke);
    list.append(item);
  }
  $("token-empty").hidden = shown.length > 0;
  $("token-error").textContent = "";
  $("token-demo").hidden = !data.isDemo;
}

async function copy(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Select and copy it";
  }
  setTimeout(() => (button.textContent = button.dataset.label), 2000);
}

// In the demo, trying to make or revoke a token points at the note that says
// it's off, instead of an error repeating it (#202).
function nudgeDemoNote() {
  const note = $("token-demo");
  note.classList.remove("nudge");
  void note.offsetWidth; // restart the highlight
  note.classList.add("nudge");
  note.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

export function setupTokens({ reload }) {
  const form = $("token-form");
  for (const id of ["token-copy", "command-copy"]) $(id).dataset.label = $(id).textContent;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    $("token-error").textContent = "";
    $("token-saved").textContent = "";
    if (data.isDemo) return nudgeDemoNote();
    const name = form.name.value.trim();
    if (!name) return ($("token-error").textContent = "Give the token a name, so you can tell it apart later.");
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const made = await data.makeToken({
        name,
        scope: form.scope.value,
        expires_in_days: Number(form.expires.value),
      });
      form.reset();
      $("token-value").textContent = made.key;
      $("token-command").textContent = mcpCommand(made.key, location.origin);
      $("token-new").hidden = false;
      $("token-new").scrollIntoView({ block: "start" });
      await reload();
    } catch (failure) {
      $("token-error").textContent = failure.message;
    } finally {
      button.disabled = false;
    }
  });
  $("token-copy").addEventListener("click", (e) => copy($("token-value").textContent, e.currentTarget));
  $("command-copy").addEventListener("click", (e) => copy($("token-command").textContent, e.currentTarget));
  $("token-done").addEventListener("click", clearNewToken);
  $("token-list").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-revoke]");
    if (!button) return;
    // The demo changes nothing, so it doesn't ask "are you sure?" first: it says so (#202).
    if (data.isDemo) return nudgeDemoNote();
    if (!confirm(`Revoke "${button.dataset.name}"? Anything using it stops working at once. This can't be undone.`)) return;
    $("token-error").textContent = "";
    try {
      await data.revokeToken(button.dataset.revoke);
      await reload();
      $("token-saved").textContent = `Revoked "${button.dataset.name}".`;
    } catch (failure) {
      $("token-error").textContent = failure.message;
    }
  });
}
