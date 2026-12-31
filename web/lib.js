// Pure functions behind the dashboard: no DOM, no network, so Node can test
// them (web/tests). Times are shown in the viewer's own time zone.

/** Read a time from the API. The database stores UTC without a zone, and
 * some answers pass that on: without this, browsers read it as local time. */
export function parseTime(value) {
  if (value instanceof Date) return value;
  const text = String(value);
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text : `${text}Z`);
}

/** Escape text before it goes into HTML: site names and errors are user data. */
export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** "12 min", "3 h 5 min", "14 d 3 h": how long something has lasted. */
export function lasted(fromIso, now) {
  const minutes = Math.max(0, Math.floor((now - parseTime(fromIso)) / 60000));
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const mins = minutes % 60;
  if (days) return hours ? `${days} d ${hours} h` : `${days} d`;
  if (hours) return mins ? `${hours} h ${mins} min` : `${hours} h`;
  return `${mins} min`;
}

export const STATUS_WORDS = {
  down: "Down",
  recovering: "Settling",
  waiting: "First check soon",
  up: "Up",
  paused: "Paused",
};

/** The pill on a site card: "Down · 12 min", "Up · 14 d 3 h", "Paused". */
export function statusPill(site, now) {
  const words = STATUS_WORDS[site.status] ?? site.status;
  if (!site.status_since || site.status === "waiting") return words;
  return `${words} · ${lasted(site.status_since, now)}`;
}

export function formatMs(ms) {
  return ms == null ? "—" : `${Math.round(ms)} ms`;
}

export function formatPercent(value) {
  if (value == null) return "—";
  return `${value.toFixed(value === 100 ? 0 : 2)}%`;
}

export function clock(iso) {
  return parseTime(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

/** "5:11 PM" today; "2 Dec, 11:56 AM" on any other day, so an old time
 * doesn't pass for a recent one. */
export function when(iso, now) {
  const moment = parseTime(iso);
  if (localDay(moment) === localDay(now)) return clock(moment);
  return `${moment.toLocaleDateString([], { day: "numeric", month: "short" })}, ${clock(moment)}`;
}

/** A round top for a chart's y axis: 100, 150, 200, 300, 500, 1000, ... */
export function niceMax(values) {
  const top = Math.max(0, ...values.filter((v) => v != null));
  const steps = [100, 150, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000];
  return steps.find((s) => s >= top * 1.1) ?? Math.ceil(top / 1000) * 1000;
}

/** Chart coordinates for each bucket; null where there were no good checks,
 * so the line breaks instead of inventing a value. */
export function chartPoints(series, width, height, max) {
  const last = Math.max(1, series.length - 1);
  return series.map((p, i) =>
    p.avg_ms == null ? null : [(i / last) * width, height - (p.avg_ms / max) * height]
  );
}

function segments(points) {
  const out = [];
  let run = [];
  for (const p of points) {
    if (p) run.push(p);
    else if (run.length) (out.push(run), (run = []));
  }
  if (run.length) out.push(run);
  return out;
}

const f = (n) => Number(n.toFixed(1));

/** A smooth line through the points (Catmull-Rom as cubic Béziers), broken
 * at gaps. A lone point becomes a short flat stroke so it still shows. */
export function smoothPath(points) {
  return segments(points)
    .map((run) => {
      if (run.length === 1) {
        const [x, y] = run[0];
        return `M${f(x - 2)} ${f(y)}L${f(x + 2)} ${f(y)}`;
      }
      let d = `M${f(run[0][0])} ${f(run[0][1])}`;
      for (let k = 0; k < run.length - 1; k++) {
        const p0 = run[k - 1] ?? run[k];
        const p1 = run[k];
        const p2 = run[k + 1];
        const p3 = run[k + 2] ?? p2;
        const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
        const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
        d += `C${f(c1[0])} ${f(c1[1])} ${f(c2[0])} ${f(c2[1])} ${f(p2[0])} ${f(p2[1])}`;
      }
      return d;
    })
    .join("");
}

/** The shaded area under smoothPath, closed down to the baseline. */
export function areaPath(points, baseline) {
  return segments(points)
    .filter((run) => run.length > 1)
    .map((run) => {
      const line = smoothPath(run).replace(/^M/, "L");
      return `M${f(run[0][0])} ${baseline}${line}L${f(run[run.length - 1][0])} ${baseline}Z`;
    })
    .join("");
}

/** Spans of buckets where every check failed, as [startIndex, endIndex]. */
export function failedSpans(series) {
  const spans = [];
  series.forEach((p, i) => {
    const allFailed = p.checks > 0 && p.failed === p.checks;
    const prev = spans[spans.length - 1];
    if (!allFailed) return;
    if (prev && prev[1] === i - 1) prev[1] = i;
    else spans.push([i, i]);
  });
  return spans;
}

function localDay(date) {
  return `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`;
}

/** The last `count` days, oldest first, each marked with the worst incident
 * that started on it: "down" beats "ssl". */
export function dayChips(incidents, now, count = 13) {
  const worst = new Map();
  for (const incident of incidents) {
    const key = localDay(parseTime(incident.started_at));
    if (worst.get(key) !== "down") worst.set(key, incident.kind);
  }
  return Array.from({ length: count }, (_, i) => {
    const day = new Date(now);
    day.setHours(0, 0, 0, 0);
    day.setDate(day.getDate() - (count - 1 - i));
    return {
      date: day,
      num: day.getDate(),
      dow: day.toLocaleDateString([], { weekday: "short" }),
      incident: worst.get(localDay(day)) ?? null,
      today: i === count - 1,
    };
  });
}

/** What happened today, newest first: problems starting, sites coming back,
 * and the alerts sent about them. */
export function todayEvents(incidents, now) {
  const today = localDay(now);
  const events = [];
  const add = (at, kind, title, detail) => {
    if (at && localDay(parseTime(at)) === today) events.push({ at, kind, title, detail });
  };
  for (const i of incidents) {
    const name = i.website_name;
    if (i.kind === "ssl") {
      add(i.started_at, "problem", `${name}: certificate isn't valid`, i.last_error ?? "");
      add(i.recovered_at, "good", `${name}: certificate valid again`, "");
    } else {
      add(i.started_at, "problem", `${name} stopped answering`, i.last_error ?? "");
      const bounced = i.times_down > 1 ? `Went down ${i.times_down} times` : "";
      add(i.recovered_at, "good", `${name} is back up`, bounced);
    }
    for (const alert of i.alerts ?? []) {
      if (alert.status !== "sent") continue;
      const how = alert.channel === "slack" ? "Posted to Slack" : "Emailed you";
      const what = { down: "is down", back_up: "is back up", ssl_invalid: "certificate", ssl_fixed: "certificate fixed" }[alert.kind] ?? alert.kind;
      add(alert.sent_at, "alert", `${how}: ${name} ${what}`, "");
    }
  }
  return events.sort((a, b) => parseTime(b.at) - parseTime(a.at));
}

/** The short list at the top right: sites down or settling, then certificates
 * that are invalid or inside their warning time. */
export function needsYou(sites, now) {
  const items = [];
  for (const s of sites) {
    if (s.status === "down") {
      items.push({ tone: "down", site: s, title: `${s.name} is down`, detail: s.last_error ?? "No answer", pill: lasted(s.status_since, now) });
    } else if (s.status === "recovering") {
      items.push({ tone: "warn", site: s, title: `${s.name} is settling`, detail: "Back up; watching for 30 minutes", pill: lasted(s.status_since, now) });
    }
  }
  for (const s of sites) {
    const c = s.certificate;
    if (c.check_enabled === false) continue; // checks are off: what we know is stale
    if (c.valid === false) {
      items.push({ tone: "down", site: s, title: `${s.name} certificate`, detail: c.error ?? "Not valid", pill: "invalid" });
    } else if (c.days_left != null && c.days_left <= c.warning_days) {
      items.push({ tone: "warn", site: s, title: `${s.name} certificate`, detail: "Renew it before it expires", pill: `${c.days_left} d` });
    }
  }
  return items;
}

// --- Pages beyond the overview ----------------------------------------------------

/** "#/sites/<id>" → { page: "site", id }; "#/incidents", "#/alerts"; anything
 * else is the overview. */
export function parseRoute(hash) {
  const parts = String(hash ?? "").replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "sites" && parts[1]) return { page: "site", id: decodeURIComponent(parts[1]) };
  if (parts[0] === "incidents") return { page: "incidents" };
  if (parts[0] === "alerts") return { page: "alerts" };
  return { page: "overview" };
}

/** "45 s", "12 min", "3 h 5 min", "2 d 4 h": how long something lasted. */
export function formatDuration(seconds) {
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))} s`;
  return lasted(new Date(0).toISOString(), new Date(seconds * 1000));
}

export const ALERT_WORDS = {
  down: "is down",
  back_up: "is back up",
  ssl_invalid: "certificate isn't valid",
  ssl_fixed: "certificate is valid again",
  ssl_expiring: "certificate expires soon",
};

/** One line per alert: "Email: is down · sent 5:06 PM", or why it failed. */
export function alertLine(alert, now) {
  const channel = alert.channel === "slack" ? "Slack" : alert.channel === "email" ? "Email" : alert.channel;
  const what = ALERT_WORDS[alert.kind] ?? alert.kind;
  if (alert.status === "sent") return `${channel}: ${what} · sent ${when(alert.sent_at, now)}`;
  if (alert.status === "failed") return `${channel}: ${what} · not sent${alert.error ? ` (${alert.error})` : ""}`;
  return `${channel}: ${what} · waiting to send`;
}

export const INCIDENT_STATE_WORDS = { open: "Ongoing", recovering: "Settling", resolved: "Resolved" };

/** What an incident went through, oldest first, for its timeline. */
export function incidentTimeline(incident, now) {
  const down = incident.kind !== "ssl";
  const steps = [{ at: incident.started_at, text: down ? "Stopped answering" : "Certificate stopped being valid" }];
  if (incident.times_down > 1) {
    steps.push({ at: incident.last_failed_at, text: `Failed again (down ${incident.times_down} times in all)` });
  }
  if (incident.recovered_at) steps.push({ at: incident.recovered_at, text: down ? "Answering again" : "Certificate valid again" });
  if (incident.ended_by === "checks_stopped") {
    const what = down ? "Checks paused: ended without seeing it come back" : "Certificate checks stopped: ended without seeing it fixed";
    steps.push({ at: incident.resolved_at, text: what });
  } else if (incident.resolved_at) {
    steps.push({ at: incident.resolved_at, text: down ? "Stayed up for 30 minutes: resolved" : "Resolved" });
  } else if (incident.state === "recovering") {
    steps.push({ at: null, text: "Watching for 30 minutes before calling it resolved" });
  }
  return steps.map((step) => ({ ...step, when: step.at ? when(step.at, now) : "now" }));
}

/** Open and settling incidents first, then the rest, newest first in each. */
export function sortIncidents(incidents) {
  const rank = { open: 0, recovering: 1, resolved: 2 };
  return [...incidents].sort(
    (a, b) => (rank[a.state] ?? 3) - (rank[b.state] ?? 3) || parseTime(b.started_at) - parseTime(a.started_at)
  );
}

/** The alert settings form → the PUT /notification-preferences body, or an
 * error to show. Waits are whole minutes from 0 (first failed check) to a day. */
export function preferencesBody(values) {
  const body = {};
  for (const channel of ["email", "slack"]) {
    const text = String(values[`${channel}_threshold`] ?? "").trim();
    const minutes = Number(text);
    if (text === "" || !Number.isInteger(minutes) || minutes < 0 || minutes > 1440) {
      return { error: `${channel === "email" ? "Email" : "Slack"}: wait a whole number of minutes, 0 to 1440.` };
    }
    body[channel] = { enabled: Boolean(values[`${channel}_enabled`]), threshold_minutes: minutes };
  }
  return { body };
}

// How sure the explainer is, in words: no scores, no colours.
export const CONFIDENCE_WORDS = { high: "Fairly sure", medium: "Probably", low: "A guess" };

/** What an incident card says about its AI explanation. `explanation` is the
 * API's (or null); `enabled` is whether the server can write one. Returns
 * null when there is nothing to show at all. */
export function explanationView(explanation, enabled) {
  if (!explanation) {
    return enabled ? { state: "none", action: "Explain this incident" } : null;
  }
  const again = enabled ? "Explain again" : null;
  if (explanation.status === "pending") {
    return { state: "pending", text: "Claude is reading the checks…", action: null };
  }
  if (explanation.status === "failed") {
    return { state: "failed", text: `No explanation this time: ${explanation.error}.`, action: again };
  }
  const sure = CONFIDENCE_WORDS[explanation.confidence] ?? "";
  return {
    state: "done",
    cause: explanation.likely_cause,
    happened: explanation.what_happened,
    checks: explanation.check_first,
    sure: explanation.unsure_because ? `${sure}. ${explanation.unsure_because}` : sure,
    cited: explanation.cited,
    action: again,
  };
}
