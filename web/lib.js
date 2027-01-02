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
  refusing: "Refusing checks",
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

/** What happened today, newest first: problems starting, sites coming back,
 * and the alerts sent about them. */
export function todayEvents(incidents, now) {
  const today = localDay(now);
  return incidentEvents(incidents, (at) => localDay(at) === today)
    .sort((a, b) => parseTime(b.at) - parseTime(a.at));
}

/** What happened, in words: incidents starting and ending, and alerts sent,
 * for the moments `keep` (a Date test) accepts, in no particular order. "Today"
 * and a snapshot's "What happened" (#218) share the wording. */
export function incidentEvents(incidents, keep) {
  const events = [];
  const add = (at, kind, title, detail) => {
    if (at && keep(parseTime(at))) events.push({ at, kind, title, detail });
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
  return events;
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
    const renewal = c.renewal;
    if (c.valid === false) {
      items.push({ tone: "down", site: s, title: `${s.name} certificate`, detail: c.error ?? "Not valid", pill: "invalid",
        href: "#/certificates" });
    } else if (renewal?.state === "late") {
      items.push({ tone: "warn", site: s, title: `${s.name} certificate hasn't renewed`,
        detail: `Usually renews with about ${renewal.usual_days_left} days left. Check its automatic renewal.`,
        pill: `${c.days_left} d left`, href: "#/certificates" });
    } else if (renewal?.state === "on_track" && c.days_left > 7) {
      // It renews itself, and it isn't late: nothing for you to do yet (#192).
    } else if (c.days_left != null && c.days_left <= c.warning_days) {
      items.push({ tone: "warn", site: s, title: `${s.name} certificate`, detail: "Renew it before it expires", pill: `${c.days_left} d`,
        href: "#/certificates" });
    }
  }
  return items;
}

// --- Certificates (#192) -------------------------------------------------------------

const RUNWAY_DAYS = 90; // a full bar: Let's Encrypt's lifetime, the most common

const dayMonth = (iso) => parseTime(iso).toLocaleDateString([], { day: "numeric", month: "short" });

/** The Certificates section: every checked https site, soonest to expire
 * first (invalid ones before all). tone: "down", "warn" (renewal late, or
 * close to expiry without an on-track renewal) or "calm". */
export function certificateRows(sites) {
  const rows = sites
    .filter((s) => s.status !== "paused" && s.url.startsWith("https:") && s.certificate.check_enabled !== false)
    .map((s) => {
      const c = s.certificate, r = c.renewal ?? { state: "unknown" };
      const usual = r.usual_days_left;
      if (c.valid === false) {
        return { site: s, days: -1, width: 0, tone: "down", label: "invalid", note: c.error ?? "Not valid" };
      }
      if (c.days_left == null) {
        return { site: s, days: Infinity, width: 0, tone: "calm", label: "not checked yet", note: "Its first check runs within a day" };
      }
      const late = r.state === "late";
      const soon = c.days_left <= 7 || (r.state !== "on_track" && c.days_left <= c.warning_days);
      const note = late ? `Usually renews with about ${usual} days left · ${r.late_by_days} days late`
        : r.state === "on_track" ? `Renews with about ${usual} days left`
        : r.state === "learning" ? "Still learning when it renews"
        : "";
      return { site: s, days: c.days_left, width: Math.min(1, Math.max(0, c.days_left) / RUNWAY_DAYS),
        tone: late || soon ? "warn" : "calm", label: `${c.days_left} day${c.days_left === 1 ? "" : "s"}`, note };
    });
  return rows.sort((a, b) => a.days - b.days || a.site.name.localeCompare(b.site.name));
}

// --- The Certificates page (#206) --------------------------------------------------

const DAY_MS = 86400000;
const NUMBER_WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const numberWord = (n) => NUMBER_WORDS[n] ?? String(n);
const dayMonthLong = (at) => parseTime(at).toLocaleDateString([], { day: "numeric", month: "long" });
const dayMonthYear = (at) => parseTime(at).toLocaleDateString([], { day: "numeric", month: "long", year: "numeric" });

/** When a site's current certificate expires: from its timeline, or from days left. */
export function expiryOf(site, now) {
  const current = site.certificate.renewal?.certificates?.at(-1);
  if (current) return parseTime(current.expires);
  const left = site.certificate.days_left;
  return left == null ? null : new Date(+now + left * DAY_MS);
}

/** The page's first line: what needs you, or that nothing does. */
export function certificateAnswer(sites, now) {
  const rows = certificateRows(sites);
  if (!rows.length) return null;
  const wanted = rows.filter((r) => r.tone !== "calm");
  const others = rows.length - wanted.length;
  const detail = others
    ? `${wanted.length ? `The other ${others === 1 ? "one has" : `${numberWord(others)} have`}` : "Every one has"} time left. PulseCheck checks each certificate every day and learns when it usually renews.`
    : "PulseCheck checks each certificate every day and learns when it usually renews.";
  if (!wanted.length) return { title: "Every certificate has time left.", detail, tone: "calm" };
  if (wanted.length > 1) {
    return { title: `${numberWord(wanted.length)[0].toUpperCase()}${numberWord(wanted.length).slice(1)} certificates need you: ${listWords(wanted.map((r) => r.site.name))}.`,
      detail, tone: wanted.some((r) => r.tone === "down") ? "down" : "warn" };
  }
  const [{ site, tone }] = wanted;
  const expiry = expiryOf(site, now);
  const title = site.certificate.valid === false ? `${site.name} certificate isn't valid.`
    : site.certificate.renewal?.state === "late" ? `${site.name} hasn't renewed. It expires on ${dayMonthLong(expiry)}.`
    : `${site.name} certificate expires on ${dayMonthLong(expiry)}.`;
  return { title, detail, tone };
}

/** The timeline: one row per site with a certificate history, on one calendar.
 * Positions are 0–1 across the span. Earlier certificates end where the next
 * one took over; only the current one runs to its expiry. */
export function certificateTimeline(sites, now) {
  const rows = certificateRows(sites).filter((r) => r.site.certificate.renewal?.certificates?.length);
  if (!rows.length) return null;
  const all = rows.flatMap((r) => r.site.certificate.renewal.certificates);
  const monthStart = (d) => new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1));
  const earliest = Math.max(Math.min(...all.map((c) => +parseTime(c.seen))), +now - 183 * DAY_MS);
  const latest = Math.max(...all.map((c) => +parseTime(c.expires)), +now + 60 * DAY_MS);
  const start = monthStart(new Date(earliest));
  const last = new Date(latest);
  const end = new Date(Date.UTC(last.getUTCFullYear(), last.getUTCMonth() + 1, 1));
  const span = end - start;
  const at = (d) => Math.min(1, Math.max(0, (parseTime(d) - start) / span));
  const months = [];
  for (let m = new Date(start); m <= end; m = new Date(Date.UTC(m.getUTCFullYear(), m.getUTCMonth() + 1, 1))) {
    months.push({ at: at(m), label: m.toLocaleDateString([], { month: "short", timeZone: "UTC" }) + (m.getUTCMonth() === 0 ? ` ${m.getUTCFullYear()}` : "") });
  }
  return {
    today: at(now),
    months,
    rows: rows.map(({ site, tone, days, label }) => {
      const r = site.certificate.renewal;
      const certs = r.certificates;
      const bars = certs.map((c, i) => {
        const current = i === certs.length - 1;
        const to = current ? c.expires : certs[i + 1].seen;
        return { from: at(c.seen), to: at(to), current };
      }).filter((b) => b.to > b.from);
      const expires = certs.at(-1).expires;
      const usualAt = r.usual_days_left != null && ["on_track", "late"].includes(r.state)
        ? at(new Date(+parseTime(expires) - r.usual_days_left * DAY_MS)) : null;
      const note = tone === "down" ? label
        : r.state === "late" ? `${label} left · usually renews with ${r.usual_days_left} left`
        : r.state === "on_track" && r.details?.next_renewal_at ? `${label} left · renews about ${dayMonth(r.details.next_renewal_at)}`
        : r.state === "learning" ? `${label} left · still learning when it renews`
        : `${label} left`;
      return { site, tone: r.state === "late" || tone === "down" ? tone : "calm", days, bars, usualAt, note };
    }),
  };
}

/** Heads-ups for sites whose next certificate must be shorter than the ones they have. */
export function shorterCertificates(sites) {
  return sites.filter((s) => s.status !== "paused" && s.certificate.renewal?.details?.shorter_limit)
    .map((s) => {
      const d = s.certificate.renewal.details, limit = d.shorter_limit;
      const ratio = d.lifetime_days / limit.days;
      const often = ratio >= 2.5 ? `about ${numberWord(Math.round(ratio))} times as often`
        : ratio >= 1.7 ? "about twice as often" : "more often";
      return { site: s, text: `${s.name} certificates last ${d.lifetime_days} days. Certificates issued from ${dayMonthYear(limit.since)} can last at most ${limit.days} days, so its next one will need renewing ${often}. Worth making sure its renewal is automatic.` };
    });
}

const NOT_KNOWN = "Not known yet";

/** "TLSv1.3" → "TLS 1.3". */
export const tlsWords = (version) => (version ? version.replace(/^TLSv/, "TLS ") : null);

/** The "Each certificate" table: one row of words per site. */
export function certificateFacts(sites, now = new Date()) {
  return certificateRows(sites).filter((r) => r.site.certificate.renewal?.details).map((row) => {
    const { site } = row;
    const r = site.certificate.renewal, d = r.details;
    // A short intermediate name helps ("Let's Encrypt (E5)"); a long one only repeats the organisation.
    const issuer = d.issuer_org && d.issuer && d.issuer.length <= 12 ? `${d.issuer_org} (${d.issuer})` : d.issuer_org ?? d.issuer ?? NOT_KNOWN;
    const times = d.renewals_this_year;
    let renewed;
    if (!times) renewed = r.certificates?.length === 1 ? "Not yet: one certificate so far" : "Not in the past year";
    else {
      const [few, most] = d.renewed_days_left;
      const count = times === 1 ? "Once" : `${times} times`;
      renewed = few === most ? `${count} this year, ${times === 1 ? "with" : "always with"} ${few} days left` : `${count} this year, with ${few}–${most} days left`;
    }
    const invalid = d.invalid_times ? `${d.invalid_times === 1 ? "Once" : `${d.invalid_times} times`}, for ${formatDuration(d.invalid_seconds)}` : "Never";
    const connection = [tlsWords(d.tls_version), d.key].filter(Boolean).join(" · ") || NOT_KNOWN;
    const names = d.names.length > 3 ? `${d.names.slice(0, 3).join(", ")} and ${d.names.length - 3} more` : d.names.join(", ");
    return { site, names, issuer, lasts: d.lifetime_days ? `${d.lifetime_days} days` : NOT_KNOWN, renewed, invalid, connection,
      status: certificateStatus(row), expires: expiryWords(site, now), next: nextRenewal(r) };
  });
}

/** A certificate's state in two or three words, and its tone: "down", "warn" or "ok". */
export function certificateStatus(row) {
  const c = row.site.certificate, state = c.renewal?.state;
  if (c.valid === false) return { tone: "down", word: "Not valid" };
  if (c.days_left == null) return { tone: "calm", word: "Not checked yet" };
  if (state === "late") return { tone: "warn", word: "Renewal overdue" };
  if (row.tone === "warn") return { tone: "warn", word: "Expires soon" };
  if (state === "on_track") return { tone: "ok", word: "Renews on time" };
  if (state === "learning") return { tone: "ok", word: "Learning" };
  return { tone: "ok", word: "Time left" };
}

/** When it expires: the date, and the days left. */
function expiryWords(site, now) {
  const c = site.certificate;
  if (c.valid === false || c.days_left == null) return { date: "—", left: c.valid === false ? (c.error ?? "Not valid") : "" };
  const at = expiryOf(site, now);
  return { date: at.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }),
    left: `${c.days_left} day${c.days_left === 1 ? "" : "s"} left` };
}

/** Its next renewal, as far as PulseCheck can tell. */
function nextRenewal(renewal) {
  const at = renewal?.details?.next_renewal_at;
  if (renewal?.state === "late") return `Overdue by ${renewal.late_by_days} day${renewal.late_by_days === 1 ? "" : "s"}`;
  if (renewal?.state === "on_track" && at) return `About ${dayMonth(at)}`;
  if (renewal?.state === "learning") return "Not known yet: needs two renewals";
  return "Not known yet";
}

/** The four numbers at the top of the Certificates page. */
export function certificateStats(sites, now) {
  const rows = certificateRows(sites);
  if (!rows.length) return null;
  const wanted = rows.filter((r) => r.tone !== "calm");
  const next = rows.find((r) => r.site.certificate.valid !== false && r.site.certificate.days_left != null);
  const details = rows.map((r) => r.site.certificate.renewal?.details).filter(Boolean);
  const renewals = details.reduce((sum, d) => sum + (d.renewals_this_year ?? 0), 0);
  const lateRenewals = details.filter((d) => d.renewed_days_left?.[0] < 0).length;
  const invalidSeconds = details.reduce((sum, d) => sum + (d.invalid_seconds ?? 0), 0);
  const invalidSites = details.filter((d) => d.invalid_times).length;
  return {
    wanted: { value: String(wanted.length), detail: `of ${rows.length} certificate${rows.length === 1 ? "" : "s"}`,
      tone: wanted.some((r) => r.tone === "down") ? "down" : wanted.length ? "warn" : "ok" },
    next: next
      ? { value: next.label, detail: `${next.site.name} · ${expiryOf(next.site, now).toLocaleDateString([], { day: "numeric", month: "short" })}`,
          tone: next.tone === "calm" ? "" : next.tone }
      : { value: "—", detail: "Nothing checked yet", tone: "" },
    renewals: { value: String(renewals),
      detail: !renewals ? "None seen yet" : lateRenewals ? `${lateRenewals === 1 ? "One site" : `${lateRenewals} sites`} renewed after expiry` : "All before expiry",
      tone: lateRenewals ? "warn" : "" },
    invalid: { value: invalidSeconds ? formatDuration(invalidSeconds) : "None",
      detail: invalidSites ? `${invalidSites === 1 ? "One site" : `${invalidSites} sites`}, past year` : "Past year", tone: invalidSeconds ? "warn" : "" },
  };
}

/** How many certificates want attention: the Certificates icon's badge. */
export function certificatesWanted(sites) {
  return certificateRows(sites).filter((r) => r.tone !== "calm").length;
}

/** The names of the sites whose certificate checks are off, for one quiet line. */
export function certificatesOff(sites) {
  return sites.filter((s) => s.status !== "paused" && s.url.startsWith("https:") && s.certificate.check_enabled === false)
    .map((s) => s.name);
}

/** A site's renewals, newest first, in words. */
export function renewalLines(renewal) {
  return [...(renewal?.renewals ?? [])].reverse().map((r) => {
    const when = dayMonth(r.at);
    const by = r.issuer ? ` (${r.issuer})` : "";
    return r.days_left >= 0
      ? `Renewed ${when} with ${r.days_left} day${r.days_left === 1 ? "" : "s"} left${by}`
      : `Renewed ${when}, ${-r.days_left} day${r.days_left === -1 ? "" : "s"} after it expired${by}`;
  });
}

/** Worth knowing, nothing to fix: sites that refuse PulseCheck's checks. They
 * answer, but won't serve an automated check, so PulseCheck can't tell whether
 * they're up (the site's own setting, often a block on cloud addresses). */
export function forYourInformation(sites, now) {
  return sites
    .filter((s) => s.status === "refusing")
    .map((s) => ({
      tone: "warn", site: s, title: `${s.name} is refusing checks`,
      detail: "It may be up, but it won't serve PulseCheck's checks.",
      pill: s.status_since ? lasted(s.status_since, now) : "",
    }));
}

/** On a refusing site's page: what it means, and what its owner can do. */
export function refusingNote(site) {
  const code = /HTTP (\d{3})/.exec(site.last_error ?? "")?.[1];
  return `${site.name} answers PulseCheck${code ? ` with HTTP ${code}` : ""}, but won't serve it, so PulseCheck ` +
    "can't tell whether it's up. These checks open no incidents, send no alerts and are left out of uptime. " +
    "Sites often refuse cloud servers' addresses or unnamed clients. If it's your site, allow requests " +
    "whose User-Agent starts with PulseCheck/.";
}

// --- The overview's sentences -------------------------------------------------

export const SPAN_WORDS = { Days: "in the last 24 hours", Weeks: "in the last 7 days", Months: "in the last 30 days" };

/** "Shop", "Shop and Blog", "Shop, Blog and Docs". */
export function listWords(names) {
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** "1 minute", "53 minutes", "2 h 5 min". */
export function minutesWords(minutes) {
  const m = Math.max(1, Math.round(minutes));
  if (m < 60) return `${m} minute${m === 1 ? "" : "s"}`;
  return m % 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m / 60} h`;
}

const siteHref = (site) => `#/sites/${encodeURIComponent(site.id)}`;

/** The one-line answer at the top of the overview: what needs you now, or
 * that nothing does. Null when no site is being checked. */
export function overviewStatus(sites, incidents, now) {
  const watched = sites.filter((s) => s.status !== "paused");
  if (!watched.length) return null;
  const down = watched.filter((s) => s.status === "down");
  const answering = watched.filter((s) => s.status === "up" || s.status === "recovering");
  if (down.length) {
    const others = watched.length - down.length;
    const rest = !others ? ""
      : answering.length === others ? (others === 1 ? " Your other site is answering." : ` Your other ${others} sites are answering.`)
      : ` ${answering.length} of your other ${others} are answering.`;
    if (down.length > 1) {
      return { tone: "down", head: `${down.length} sites are down.${rest}`,
        body: `${listWords(down.map((s) => s.name))} stopped answering.`, href: "#/incidents", link: "See the incidents" };
    }
    const site = down[0];
    const open = incidents.find((i) => i.website_id === site.id && i.kind === "down" && i.state === "open");
    const alert = open?.alerts?.find((a) => a.status === "sent" && a.kind === "down");
    const told = alert ? ` We ${alert.channel === "slack" ? "posted to Slack" : "emailed you"} at ${clock(alert.sent_at)}.` : "";
    const since = site.status_since ? `Down ${lasted(site.status_since, now)}, since ${clock(site.status_since)}` : "Down";
    const error = site.last_error ? ` ${site.last_error.replace(/\.?$/, ".")}` : "";
    return { tone: "down", head: `${site.name} is down.${rest}`,
      body: `${since}.${error}${told}`, href: siteHref(site), link: `Open ${site.name}` };
  }
  const head = answering.length === watched.length
    ? (watched.length === 1 ? "Your site is answering." : `All ${watched.length} sites are answering.`)
    : `${answering.length} of ${watched.length} sites are answering.`;
  const notes = [];
  const settling = watched.filter((s) => s.status === "recovering");
  if (settling.length) {
    notes.push(`${listWords(settling.map((s) => s.name))} ${settling.length > 1 ? "are" : "is"} back up; we watch for 30 minutes before calling it over.`);
  }
  const refusing = watched.filter((s) => s.status === "refusing");
  if (refusing.length) {
    const names = listWords(refusing.map((s) => s.name));
    notes.push(refusing.length > 1
      ? `${names} are refusing PulseCheck's checks: they may be up, but they won't say.`
      : `${names} is refusing PulseCheck's checks: it may be up, but it won't say.`);
  }
  const waiting = watched.filter((s) => s.status === "waiting");
  if (waiting.length) notes.push(`${listWords(waiting.map((s) => s.name))}: the first check runs within 5 minutes.`);
  return { tone: settling.length ? "warn" : "up", head, body: notes.join(" "),
    ...(settling.length === 1 ? { href: siteHref(settling[0]), link: `Open ${settling[0].name}` } : {}) };
}

/** The middle of the sites' typical response times: the "typical site". */
export function typicalSite(sites) {
  const values = sites.map((s) => s.response_ms_p50).filter((v) => v != null).sort((a, b) => a - b);
  return values.length ? values[Math.floor((values.length - 1) / 2)] : null;
}

// --- Each site against its own usual speed (#191) -----------------------------------
// The server decides what's unusual (app/usual_speed.py); these say it in words.


// --- The overview's ribbons (#208) -----------------------------------------------
// One ribbon per site, touching, like cron-job.org's execution history. A
// ribbon's thickness is how long the site took against its own usual, so a
// site at its usual keeps a steady thickness and a slow one swells. Ribbons
// are stacked calmest first, so a slow site swells on top and moves nothing.

export const RIBBON_MAX = 4; // thicker than 4× usual is drawn as 4×
const RIBBON_FAILED = 0.35; // a failed stretch: a thin band, so the ribbon doesn't vanish

const middle = (values) => {
  const sorted = values.filter((v) => v != null).sort((a, b) => a - b);
  return sorted.length ? sorted[Math.floor((sorted.length - 1) / 2)] : null;
};

/** The thickness of a site's ribbon in each time slice: its time against its
 * usual (or, while it's still learning, against its own median), kept between
 * 0.2 and RIBBON_MAX. A slice with no checks is 0; all checks failed, thin. */
export function ribbonThickness(site) {
  const own = middle(site.series.map((p) => p.median_ms));
  return site.series.map((p) => {
    if (!p.checks) return 0;
    if (p.median_ms == null) return RIBBON_FAILED;
    const base = p.usual_ms ?? own;
    return Math.min(RIBBON_MAX, Math.max(0.2, p.median_ms / base));
  });
}

/** The ribbons, bottom to top: each site's lower and upper edge in every slice,
 * which slices were slower than usual and which failed, and the stack's height. */
export function ribbonStack(sites) {
  const shown = sites.filter((s) => s.status !== "paused" && s.series.some((p) => p.median_ms != null));
  const peak = (s) => (s.speed?.state === "unusual" ? s.speed.peak_ratio ?? 2 : 0);
  shown.sort((a, b) => peak(a) - peak(b) || a.name.localeCompare(b.name));
  const count = Math.max(0, ...shown.map((s) => s.series.length));
  let floor = Array(count).fill(0);
  const bands = shown.map((site) => {
    const thick = ribbonThickness(site);
    const lower = floor;
    const upper = lower.map((v, i) => v + (thick[i] ?? 0));
    floor = upper;
    return {
      site, lower, upper,
      unusual: site.series.map((p) => Boolean(p.unusual)),
    };
  });
  return { bands, height: Math.max(1, ...floor) };
}


// Where a check's time goes (#203), in the order it's spent: stacked from
// the bottom, so the ribbons read left to right like the request itself.
export const PHASES = [
  { key: "connect_ms", name: "Connecting", hint: "the network or the address lookup" },
  { key: "tls_ms", name: "Secure handshake", hint: "setting up https" },
  { key: "wait_ms", name: "Waiting for the server", hint: "the server working out its answer" },
  { key: "download_ms", name: "Downloading", hint: "the size of the page" },
];

/** A site's series as stacked phase ribbons: each band's lower and upper
 * edge per bucket, null where the bucket isn't split into phases. A phase no
 * bucket measured (the handshake of a plain-http site) is left out. `whole`
 * is the typical time of buckets that have answers but no phases (checks from
 * before #203, or pings), drawn as one plain band so the graph has no hole. */
export function phaseStack(series) {
  const shown = PHASES.filter((ph) => series.some((p) => p.phases?.[ph.key] != null));
  let floor = series.map((p) => (p.phases ? 0 : null));
  const bands = shown.map((phase) => {
    const lower = floor;
    const upper = series.map((p, i) => (p.phases ? lower[i] + (p.phases[phase.key] ?? 0) : null));
    floor = upper;
    return { phase, lower, upper };
  });
  const whole = series.map((p) => (!p.phases && p.median_ms != null ? p.median_ms : null));
  const tops = [...floor, ...whole].filter((v) => v != null);
  return { bands, whole, height: tops.length ? Math.max(...tops) : 0, measured: floor.filter((v) => v != null).length };
}

/** The runs of consecutive buckets that have a value: [[first, last], ...]. */
export function runs(values) {
  const found = [];
  values.forEach((v, i) => {
    if (v == null) return;
    const last = found.at(-1);
    if (last && last[1] === i - 1) last[1] = i;
    else found.push([i, i]);
  });
  return found;
}

/** 3 → "3×", 3.4 → "3.4×", 12.6 → "13×". */
export function timesWords(ratio) {
  return `${ratio >= 10 ? Math.round(ratio) : Math.round(ratio * 10) / 10}×`;
}

const lastMeasured = (site) => [...site.series].reverse().find((p) => p.ratio != null) ?? null;

/** The sentence under the graph: which sites are slower than their usual, or
 * that none are, or that PulseCheck is still learning what usual is. */
export function speedStory(sites, view) {
  const watched = sites.filter((s) => s.status !== "paused" && s.speed);
  if (!watched.length) return null;
  const unusual = watched.filter((s) => s.speed.state === "unusual")
    .sort((a, b) => Boolean(b.speed.since) - Boolean(a.speed.since) || b.speed.peak_ratio - a.speed.peak_ratio);
  const learning = watched.filter((s) => s.speed.state === "learning");
  if (!unusual.length) {
    if (learning.length === watched.length) {
      return { head: "Still learning your sites' usual speed.",
        body: "It takes about two days of checks. Until then, nothing is called slow." };
    }
    return { head: `Every site answered at its usual speed ${SPAN_WORDS[view]}.`,
      body: learning.length ? `Still learning ${listWords(learning.map((s) => s.name))}'s usual speed.` : "" };
  }
  const line = (site) => {
    const last = lastMeasured(site);
    const usual = last?.usual_ms ? ` Usually about ${last.usual_ms} ms at this hour.` : "";
    return site.speed.since
      ? `${site.name} has taken ${timesWords(last?.ratio ?? site.speed.peak_ratio)} as long as usual to answer since ${clock(site.speed.since)}.${usual}`
      : `${site.name} took ${timesWords(site.speed.peak_ratio)} as long as usual at ${clock(site.speed.peak_at)}, and is back to normal.`;
  };
  const [top, ...rest] = unusual;
  const head = unusual.length === 1
    ? (top.speed.since ? `${top.name} is slower than usual.` : `${top.name} was slower than usual ${SPAN_WORDS[view]}.`)
    : `${listWords(unusual.map((s) => s.name))} were slower than usual ${SPAN_WORDS[view]}.`;
  return { head, body: [top, ...rest].map(line).join(" "), href: siteHref(top), link: `Open ${top.name}` };
}

// --- Hovering over a graph (#195) ------------------------------------------------------

/** The bucket under the pointer: `share` is how far across the plot it is (0–1). */
export function bucketAt(share, count) {
  return Math.min(count - 1, Math.max(0, Math.round(share * (count - 1))));
}

/** A bucket's time range: "2:30 PM–3:00 PM"; with the day for the longer views. */
export function bucketWords(startIso, seconds, view) {
  const from = parseTime(startIso), to = new Date(+from + seconds * 1000);
  const range = `${clock(from)}–${clock(to)}`;
  if (view === "Days") return range;
  const day = view === "Weeks"
    ? from.toLocaleDateString([], { weekday: "short", day: "numeric" })
    : from.toLocaleDateString([], { day: "numeric", month: "short" });
  return `${day}, ${range}`;
}

const checksWords = (n) => `${n} check${n === 1 ? "" : "s"}`;

/** The overview graph's box for one bucket: each site's time against its
 * usual, with its colour, in the order the ribbons are stacked, top first, so
 * the box names the colours under the pointer (#216). Sites with no ribbon
 * come last. */
export function usualHover(sites, i, combined, seconds, view) {
  const colors = siteColors(sites);
  const stacked = ribbonStack(sites).bands.map((b) => b.site.id).reverse();
  const place = (s) => (stacked.includes(s.id) ? stacked.indexOf(s.id) : stacked.length);
  const rows = sites
    .filter((s) => s.status !== "paused" && s.series[i])
    .map((s) => {
      const p = s.series[i];
      const text = p.median_ms == null
        ? (p.checks ? "no answers" : "no checks")
        : p.ratio == null
          ? `${p.median_ms} ms · still learning its usual`
          : p.unusual
            ? `${p.median_ms} ms · ${timesWords(p.ratio)} usual (${p.usual_ms} ms)`
            : `${p.median_ms} ms · usually ${p.usual_ms} ms`;
      return { id: s.id, name: s.name, text, tone: p.unusual ? "warn" : p.median_ms == null && p.checks ? "down" : "calm",
        color: colors.get(s.id), place: place(s) };
    })
    .sort((a, b) => a.place - b.place || a.name.localeCompare(b.name))
    .map(({ place, ...row }) => row);
  const failed = combined?.[i]?.failed ?? 0;
  return {
    title: bucketWords(combined?.[i]?.start ?? sites[0]?.series[i]?.start, seconds, view),
    rows,
    note: failed ? `${checksWords(failed)} failed` : "",
  };
}

/** A site's graph box for one bucket (#203): each part's time, top of the
 * stack first as on the graph, then the typical and slowest answer and the
 * checks. A bucket not split into parts says why. */
export function siteHover(point, seconds, view) {
  const title = bucketWords(point.start, seconds, view);
  if (!point.checks) return { title, rows: [{ name: "Checks", text: "none in this time", tone: "calm" }], note: "" };
  const parts = point.phases
    ? PHASES.filter((ph) => point.phases[ph.key] != null)
      .map((ph) => ({ name: ph.name, text: `${point.phases[ph.key]} ms`, tone: "" })).reverse()
    : [];
  const rows = [
    ...parts,
    { name: "Typical answer", text: point.median_ms == null ? "no answers" : `${point.median_ms} ms`, tone: "calm" },
    { name: "Slowest", text: point.max_ms == null ? "–" : `${point.max_ms} ms`, tone: "calm" },
    { name: "Checks", text: point.failed ? `${point.checks}, ${point.failed} failed` : `${point.checks}, all fine`,
      tone: point.failed ? "down" : "calm" },
  ];
  const note = point.phases ? "Each part's typical time, so together they're close to, not exactly, the typical answer."
    : point.median_ms != null ? "Not split into parts: checked before PulseCheck timed them, or by ping." : "";
  return { title, rows, note };
}

/** The box as one sentence, for screen readers. */
export function hoverSentence({ title, rows, note }) {
  return `${title}. ${rows.map((r) => `${r.name}: ${r.text}`).join(". ")}.${note ? ` ${note}.` : ""}`;
}

/** Where the downtime went: minutes down per site inside [start, end], from
 * the down incidents that overlap it. A site still down counts until now: the
 * range can end later, at the close of its last time bucket. */
export function downtimeSummary(incidents, start, end, view, now) {
  const from = +parseTime(start), to = Math.min(+parseTime(end), +now);
  const bySite = new Map();
  for (const i of incidents) {
    if (i.kind !== "down") continue;
    const stop = i.recovered_at ?? i.resolved_at;
    const a = Math.max(+parseTime(i.started_at), from);
    const b = Math.min(stop ? +parseTime(stop) : to, to);
    if (b <= a) continue;
    const site = bySite.get(i.website_id) ?? { id: i.website_id, name: i.website_name, minutes: 0, outages: 0, ongoing: false };
    site.minutes += (b - a) / 60000;
    site.outages += 1;
    site.ongoing ||= !stop;
    bySite.set(i.website_id, site);
  }
  const sites = [...bySite.values()].sort((x, y) => y.minutes - x.minutes);
  if (!sites.length) return { head: `No downtime ${SPAN_WORDS[view]}.`, body: "" };
  const total = sites.reduce((sum, s) => sum + s.minutes, 0);
  const [top, ...rest] = sites;
  const outages = top.outages > 1 ? ` over ${top.outages} outages` : "";
  const still = top.ongoing ? ", and still going" : "";
  const body = !rest.length
    ? `All of it ${top.name}${outages}${still}.`
    : `${top.minutes > total / 2 ? "Most of it was" : "The most was"} ${top.name}: ${minutesWords(top.minutes)}${outages}${still}. `
      + `${rest.map((s) => `${s.name} ${minutesWords(s.minutes)}`).join(", ")}.`;
  return { head: `Down ${minutesWords(total)} ${SPAN_WORDS[view]}.`, body, href: siteHref(top), link: `Open ${top.name}` };
}

/** A site card's small graph: its response time over the range, broken where
 * no check succeeded. Null when there's nothing to draw. */
export function sparkline(series, width = 270, height = 56) {
  const values = series.map((p) => p.avg_ms).filter((v) => v != null);
  if (!values.length) return null;
  const pad = 3;
  const points = chartPoints(series, width, height - 2 * pad, Math.max(...values) * 1.1)
    .map((p) => p && [p[0], p[1] + pad]);
  return { line: smoothPath(points), area: areaPath(points, height), low: Math.min(...values), high: Math.max(...values) };
}

/** "3 of the last 48 checks failed", "All of the last 48 checks passed". */
export function recentWords(recent, refusing = false) {
  // Refused checks aren't in `recent`: for a refusing site, these are the
  // checks from before it started refusing.
  const before = refusing ? " before it started refusing" : "";
  if (!recent.length) return refusing ? "No answered checks yet" : "No checks yet";
  const failed = recent.filter((ok) => !ok).length;
  return failed
    ? `${failed} of the last ${recent.length} checks${before} failed`
    : `All of the last ${recent.length} checks${before} passed`;
}

// --- Pages beyond the overview ----------------------------------------------------

/** "#/sites/<id>" → { page: "site", id }; "#/incidents", "#/alerts"; anything
 * else is the overview. */
export function parseRoute(hash) {
  const parts = String(hash ?? "").replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "sites" && parts[1]) return { page: "site", id: decodeURIComponent(parts[1]) };
  if (parts[0] === "incidents") return { page: "incidents" };
  if (parts[0] === "alerts") return { page: "alerts" };
  if (parts[0] === "tokens") return { page: "tokens" };
  if (parts[0] === "certificates") return { page: "certificates" };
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

/** The token in a password reset link (/#reset=...), or null. */
export function resetTokenFrom(hash) {
  const match = /^#reset=([A-Za-z0-9_-]{20,200})$/.exec(String(hash ?? ""));
  return match ? match[1] : null;
}

export const SCOPE_WORDS = { read: "Read only", write: "Read and write" };

/** A rough span for lists: "just now", "12 min", "5 h", "1 day", "89 days". */
export function roughly(ms) {
  const minutes = Math.floor(Math.max(0, ms) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h`;
  const days = Math.floor(minutes / 1440);
  return days === 1 ? "1 day" : `${days} days`;
}

/** Working tokens first, newest first within each; revoked ones aren't listed. */
export function visibleTokens(tokens, now) {
  const expired = (t) => t.expires_at && parseTime(t.expires_at) <= now;
  return tokens.filter((t) => t.is_active).sort((a, b) => expired(a) - expired(b));
}

/** One token in words: "Read only · pc_ab12… · made 1 Jan · last used 2 h ago · expires in 89 d". */
export function tokenLine(token, now) {
  const parts = [SCOPE_WORDS[token.scope] ?? token.scope, `${token.prefix}…`];
  parts.push(`made ${parseTime(token.created_at).toLocaleDateString([], { day: "numeric", month: "short" })}`);
  if (!token.last_used_at) parts.push("never used");
  else {
    const since = roughly(now - parseTime(token.last_used_at));
    parts.push(since === "just now" ? "used just now" : `last used ${since} ago`);
  }
  if (!token.expires_at) parts.push("never expires");
  else if (parseTime(token.expires_at) <= now) parts.push("expired");
  else parts.push(`expires in ${roughly(parseTime(token.expires_at) - now)}`);
  return parts.join(" · ");
}

/** The command that adds the PulseCheck MCP server to Claude Code with this token. */
export function mcpCommand(token, appUrl) {
  return [
    "claude mcp add pulsecheck --scope user",
    `  --env PULSECHECK_TOKEN=${token}`,
    `  --env PULSECHECK_URL=${appUrl}`,
    "  -- uv run --directory /path/to/pulsecheck-mcp pulsecheck-mcp",
  ].join(" \\\n");
}

// --- Shades of "up" (#198) ------------------------------------------------------------
// Sites that are up each get a shade from mint to teal, so a page of healthy sites isn't one
// flat colour. The colours that mean something (coral, amber, grey) stay as they are.

// Each site's own colour (#213): one gradient in PulseCheck's turquoise family,
// from pale mint to deep teal, lightest to darkest. The closest pair is 9.8
// apart in CIELAB ΔE (the first greens, in no order, were 6.7), each is at
// least 50 from the amber and orange that mean needs a look and down, and all
// are readable on the page. "Up" is aqua from the same family: status always
// has words beside it, so the two are never confused.
export const SITE_COLORS = ["#9CFCAC", "#74F6A6", "#50EDAE", "#2EE0BF", "#25B6BB", "#24748F"];

/** Status colours (Grafana's): the only place green, orange and red appear. */
export const STATUS_COLORS = { ok: "#5EE0C8", warn: "#F2C25B", down: "#FF9A6B", calm: "#828A86" };

/** Each site's colour (#213): watched sites in id order are spread evenly
 * along the gradient, so a few sites get steps far apart (four take the 1st,
 * 3rd, 4th and 6th) instead of two landing side by side. The same sites always
 * get the same colours, whatever their order on the page; being down or slow
 * changes nothing. A paused site is in no graph: it's quiet grey, and leaves
 * its step to the sites still watched. Adding or pausing a site can move the
 * others along. More sites than steps: they wrap round. */
export const PAUSED_COLOR = "#5B6260";
export function siteColors(sites) {
  const sorted = [...sites].sort((a, b) => String(a.id).localeCompare(String(b.id)));
  const watched = sorted.filter((s) => s.status !== "paused");
  const steps = SITE_COLORS.length, n = watched.length;
  const step = (i) => (n === 1 ? 0 : n <= steps ? Math.round((i * (steps - 1)) / (n - 1)) : i % steps);
  const colors = new Map(sorted.filter((s) => s.status === "paused").map((s) => [s.id, PAUSED_COLOR]));
  watched.forEach((s, i) => colors.set(s.id, SITE_COLORS[step(i)]));
  return colors;
}

/** WCAG contrast ratio between two colours (#rrggbb). */
export function contrastRatio(a, b) {
  const lum = (hex) => {
    const [r, g, bl] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// ---- A snapshot of one slice of a graph (#218) ----

/** A check's result, in words: its time, a refusal, or why it failed. */
export function checkResult(c) {
  if (c.is_up) return c.response_time == null ? "Answered" : `Answered in ${c.response_time} ms`;
  const code = c.status_code;
  if (c.refused) return `Refused us${code ? ` (HTTP ${code})` : ""}`;
  const text = c.error_message ?? "Failed";
  return code && !String(text).includes(String(code)) ? `${text} (HTTP ${code})` : text;
}

const isFailure = (c) => !c.is_up && !c.refused;

/** The overview's snapshot of slice i: the slice's numbers, each site that
 * slice against its usual (in the graph's order, with its colour), the failed
 * checks, and what happened. `checks` are that slice's checks, oldest first. */
export function overviewSnapshot({ sites, i, seconds, view, checks, incidents, truncated = false }) {
  const from = parseTime(sites.find((s) => s.series[i])?.series[i].start);
  const to = new Date(+from + seconds * 1000);
  const hover = usualHover(sites, i, null, seconds, view);
  const watched = sites.filter((s) => s.status !== "paused" && s.series[i]);
  const total = watched.reduce((n, s) => n + s.series[i].checks, 0);
  const failedCount = watched.reduce((n, s) => n + s.series[i].failed, 0);
  const answering = watched.filter((s) => s.series[i].checks && s.series[i].failed < s.series[i].checks).length;
  const checked = watched.filter((s) => s.series[i].checks).length;
  const byId = new Map(sites.map((s) => [s.id, s]));
  const colors = siteColors(sites);
  return {
    from, to,
    title: bucketWords(from.toISOString(), seconds, view),
    stats: [
      { label: "Checks", value: String(total), tone: "" },
      { label: "Failed", value: String(failedCount), tone: failedCount ? "warn" : "" },
      { label: "Sites answering", value: `${answering} of ${checked}`, tone: answering < checked ? "down" : "" },
    ],
    sites: hover.rows.map((row) => {
      const s = watched.find((x) => x.id === row.id);
      const p = s.series[i];
      return { ...row, checks: !p.checks ? "no checks" : p.failed ? `${p.failed} of ${p.checks} failed` : `all ${p.checks} answered`,
        checksTone: !p.failed ? "" : p.failed === p.checks ? "down" : "warn", href: `#/sites/${s.id}` };
    }),
    failed: checks.filter(isFailure).map((c) => ({
      at: c.timestamp, site: byId.get(c.website_id)?.name ?? "A site", color: colors.get(c.website_id), result: checkResult(c),
    })),
    events: incidentEvents(incidents, (at) => at >= from && at < to).sort((a, b) => parseTime(a.at) - parseTime(b.at)),
    note: truncated ? "More checks than one snapshot lists: these are the first." : "",
  };
}

/** A site page's snapshot of slice i: the slice's numbers, then every check
 * one by one, with its result and where its time went. */
export function siteSnapshot({ point, seconds, view, checks, truncated = false }) {
  const from = parseTime(point.start), to = new Date(+from + seconds * 1000);
  return {
    from, to,
    title: bucketWords(point.start, seconds, view),
    stats: [
      { label: "Checks", value: String(point.checks), tone: "" },
      { label: "Failed", value: String(point.failed), tone: point.failed ? (point.failed === point.checks ? "down" : "warn") : "" },
      { label: "Typical answer", value: point.median_ms == null ? "none" : `${point.median_ms} ms`, tone: "" },
    ],
    checks: checks.map((c) => ({
      at: c.timestamp,
      result: checkResult(c),
      tone: c.is_up ? "" : c.refused ? "warn" : "down",
      parts: PHASES.filter((ph) => c[ph.key] != null).map((ph) => ({ name: ph.name, ms: c[ph.key] })),
    })),
    note: truncated ? "More checks than one snapshot lists: these are the first." : "",
  };
}
