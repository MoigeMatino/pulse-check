// The dashboard page: signs in, loads the data, draws it, refreshes it.
// Every value from the server that goes into HTML passes through escapeHtml.

import * as data from "./data.js";
import {
  areaPath, chartPoints, clock, parseTime, when, dayChips, escapeHtml as e, failedSpans,
  formatMs, formatPercent, needsYou, niceMax, smoothPath, statusPill, todayEvents,
} from "./lib.js";

const $ = (id) => document.getElementById(id);
const RANGE = { Days: "24h", Weeks: "7d", Months: "30d" };
const SPAN_MS = { Days: 864e5, Weeks: 7 * 864e5, Months: 30 * 864e5 };
const COMPARE = { Days: "the same hours a week earlier", Weeks: "the week before", Months: "the 30 days before" };
const TONE = { down: "#ff9a6b", recovering: "#f2c25b", waiting: "#9ca3a0", up: "#5ee0c8", paused: "#5b6260" };
const REFRESH_MS = 60_000;

const state = { view: "Days", dayBack: 0, loaded: null };

// --- Signing in ---------------------------------------------------------------

let creating = false;
function showSignIn() {
  $("app").hidden = true;
  $("signin").hidden = false;
}
$("signin-switch").addEventListener("click", () => {
  creating = !creating;
  $("signin-title").textContent = creating ? "Create an account" : "Sign in";
  $("signin-submit").textContent = creating ? "Create account" : "Sign in";
  $("signin-switch").textContent = creating ? "Have an account? Sign in" : "New here? Create an account";
  $("signin-form").password.autocomplete = creating ? "new-password" : "current-password";
  $("signin-error").textContent = "";
});
$("signin-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  $("signin-error").textContent = "";
  try {
    await (creating ? data.signUp : data.signIn)(form.email.value.trim(), form.password.value);
    form.reset();
    start();
  } catch (error) {
    $("signin-error").textContent = error.message;
  }
});
$("signout").addEventListener("click", async () => {
  if (data.isDemo) return;
  await data.signOut();
  showSignIn();
});

// --- Loading ------------------------------------------------------------------

function startOfDay(date, back) {
  const day = new Date(date);
  day.setHours(0, 0, 0, 0);
  day.setDate(day.getDate() - back);
  return day;
}

async function load() {
  const range = RANGE[state.view];
  const [main, incidents, me] = await Promise.all([data.dashboard(range), data.incidents(), data.me()]);
  // In the demo, "now" is the moment the data was recorded.
  const now = data.isDemo ? parseTime(main.generated_at) : new Date();
  let chart = main;
  let chartKey = range;
  if (state.view === "Days" && state.dayBack > 0) {
    const end = startOfDay(now, state.dayBack - 1); // midnight after that day
    chartKey = `24h-day-${state.dayBack}`;
    chart = await data.dashboard("24h", end, chartKey);
  }
  const compareEnd = new Date(parseTime(chart.generated_at) - (state.view === "Days" ? 7 * 864e5 : SPAN_MS[state.view]));
  const compare = await data.dashboard(range, compareEnd, `${chartKey}-before`);
  state.loaded = { main, chart, compare, incidents, me, now };
  render();
}

// --- Drawing ------------------------------------------------------------------

function render() {
  const { main, chart, compare, incidents, me, now } = state.loaded;
  renderTop(main, incidents, me, now);
  renderChart(chart, compare, incidents, now);
  renderCards(main.sites, now);
  renderSide(main, incidents, now);
  $("refreshed").textContent = data.isDemo ? "" : `Updated ${clock(now)} · refreshes every minute`;
}

function avatar(site, size = 28) {
  const color = TONE[site.status] ?? TONE.up;
  return `<span class="avatar" style="width:${size}px;height:${size}px;font-size:${Math.round(size * 0.4)}px;background:${color}">${e(site.name.slice(0, 1).toUpperCase())}</span>`;
}

function renderTop(main, incidents, me, now) {
  const s = main.summary;
  const watched = s.sites - s.by_status.paused; // settling sites are answering: they count as up
  $("up-pill").innerHTML = s.sites
    ? `<span class="stack" aria-hidden="true">${main.sites.slice(0, 4).map((site) => avatar(site)).join("")}</span>
       <span><b class="num">${s.by_status.up + s.by_status.recovering} of ${watched}</b> <span class="muted small">sites up</span></span>`
    : `<span class="muted">No sites yet</span>`;
  const down = s.by_status.down;
  $("down-pill").hidden = !down;
  $("down-pill").innerHTML = `<b class="num">${down}</b> <span class="small">down</span>`;
  $("account-email").textContent = me.email;
  $("account-initial").textContent = me.email.slice(0, 1).toUpperCase();
  const sentToday = todayEvents(incidents, now).filter((ev) => ev.kind === "alert").length;
  $("alerts-today").textContent = sentToday ? `${sentToday} alert${sentToday > 1 ? "s" : ""} sent today` : "No alerts today";
  $("nav-badge").hidden = !s.open_incidents;
  $("nav-badge").textContent = s.open_incidents;
  $("demo-note").hidden = !data.isDemo;
  $("signout").setAttribute("aria-label", data.isDemo ? "Demo account" : "Sign out");
}

function axisLabel(date, view) {
  if (view === "Days") return clock(date);
  if (view === "Weeks") return date.toLocaleDateString([], { weekday: "short", day: "numeric" });
  return date.toLocaleDateString([], { day: "numeric", month: "short" });
}

function renderChart(chart, compare, incidents, now) {
  const view = state.view;
  for (const button of document.querySelectorAll(".views button")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  const s = chart.summary;
  const typical = chart.sites.map((site) => site.response_ms_p50).filter((v) => v != null).sort((a, b) => a - b);
  const median = typical.length ? typical[Math.floor((typical.length - 1) / 2)] : null;
  $("chart-stats").innerHTML = `Uptime <b class="num">${formatPercent(s.uptime_percent)}</b> · typical site <b class="num">${formatMs(median)}</b> · <b class="num">${s.checks.toLocaleString()}</b> checks`;

  const ending = state.dayBack && view === "Days"
    ? startOfDay(now, state.dayBack).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })
    : { Days: "the last 24 hours", Weeks: "the last 7 days", Months: "the last 30 days" }[view];
  $("chart-scope").textContent = `Typical across your sites · ${ending}`;
  $("compare-label").textContent = COMPARE[view];

  // Day chips: only for the day view.
  $("days").hidden = view !== "Days";
  $("days").innerHTML = dayChips(incidents, now).map((chip, i, all) => {
    const back = all.length - 1 - i;
    const mark = chip.incident === "down" ? "var(--down)" : chip.incident === "ssl" ? "var(--warn)" : "transparent";
    const label = `${chip.date.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}${chip.incident ? ", had an incident" : ""}`;
    return `<button type="button" data-back="${back}" aria-pressed="${back === state.dayBack}" aria-label="${e(label)}">
      <span class="d-num num">${chip.num}</span><span class="d-dow">${e(chip.dow)}</span><span class="d-mark" style="background:${mark}"></span></button>`;
  }).join("");

  const series = s.series;
  const before = compare.summary.series;
  const max = niceMax([...series, ...before].map((p) => p.avg_ms));
  const W = 1000, H = 220;
  const points = chartPoints(series, W, H, max);
  const width = W / Math.max(1, series.length - 1);
  const spans = failedSpans(series.map((p) => ({ checks: p.failed ? 1 : 0, failed: p.failed ? 1 : 0 })));
  const shading = spans.map(([a, b]) => `<rect x="${Math.max(0, a * width - width / 2)}" y="0" width="${(b - a + 1) * width}" height="${H}" fill="#ff9a6b" opacity="0.16"></rect>`).join("");
  const grid = [0, 0.5, 1].map((t) => `<line x1="0" x2="${W}" y1="${t * H}" y2="${t * H}" stroke="#1d2123" vector-effect="non-scaling-stroke"></line>`).join("");
  $("chart").innerHTML = `
    <defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5ee0c8" stop-opacity=".30"></stop><stop offset="1" stop-color="#5ee0c8" stop-opacity=".03"></stop></linearGradient></defs>
    ${grid}${shading}
    <path d="${areaPath(points, H)}" fill="url(#fill)"></path>
    <path d="${smoothPath(chartPoints(before, W, H, max))}" fill="none" stroke="#e9ece3" stroke-width="1.6" stroke-dasharray="6 6" opacity=".6" vector-effect="non-scaling-stroke"></path>
    <path d="${smoothPath(points)}" fill="none" stroke="#5ee0c8" stroke-width="2.5" vector-effect="non-scaling-stroke"></path>`;
  const failedBuckets = series.filter((p) => p.failed).length;
  $("chart").setAttribute("aria-label",
    `Typical response time across your sites, ${ending}, on a scale up to ${max} ms. ` +
    (failedBuckets ? `Checks failed in ${failedBuckets} of ${series.length} periods.` : "No checks failed."));
  $("y-labels").innerHTML = `<span>${max} ms</span><span>${max / 2} ms</span><span>0</span>`;
  const start = parseTime(chart.start), end = parseTime(chart.end);
  $("x-labels").innerHTML = Array.from({ length: 7 }, (_, i) =>
    `<span>${e(axisLabel(new Date(+start + ((end - start) * i) / 6), view))}</span>`).join("");
}

function renderCards(sites, now) {
  if (!sites.length) {
    $("cards").innerHTML = `<p class="empty">No sites yet. Add one and its first check runs within 5 minutes.</p>${addCard()}`;
    return;
  }
  $("cards").innerHTML = sites.map((site) => {
    const color = TONE[site.status];
    // A paused site isn't being checked: its old checks would mislead.
    const recent = site.status === "paused" ? [] : site.recent_checks;
    const dots = Array.from({ length: 48 }, (_, i) => {
      const ok = recent[i - (48 - recent.length)];
      return `<span class="${ok === undefined ? "dot-none" : ok ? "dot-ok" : "dot-fail"}"></span>`;
    }).join("");
    const failed = recent.filter((ok) => !ok).length;
    const dotsLabel = site.status === "paused" ? "Paused: no checks"
      : recent.length ? `Last ${recent.length} checks: ${failed ? `${failed} failed` : "all succeeded"}` : "No checks yet";
    const last = site.last_checked
      ? `Last check ${when(site.last_checked, now)} · ${site.last_error ? e(site.last_error) : "answered fine"}`
      : site.status === "paused" ? "Paused" : "Waiting for the first check";
    const cert = site.certificate.valid === false ? "invalid" : site.certificate.days_left != null ? `${site.certificate.days_left} d` : "—";
    return `<article class="card${site.status === "down" ? " is-down" : ""}">
      <div class="card-head">${avatar(site, 44)}<div><div class="card-name">${e(site.name)}</div>
        <span class="status num" style="background:${color}">${e(statusPill(site, now))}</span></div></div>
      <div class="facts"><span><span>Uptime</span> <b class="num">${formatPercent(site.uptime_percent)}</b></span>
        <span><span>Typical</span> <b class="num">${formatMs(site.response_ms_p50)}</b></span>
        <span><span>Certificate</span> <b class="num">${cert}</b></span></div>
      <div class="rule"></div>
      <div class="last">${last}</div>
      <div class="dots" role="img" aria-label="${e(dotsLabel)}">${dots}</div>
      <div class="card-foot"><span>${e(site.url.replace(/^https?:\/\//, ""))}</span><span>one dot per check</span></div>
    </article>`;
  }).join("") + addCard();
}

function addCard() {
  return `<button type="button" class="add-card" data-action="add">+ Add a site</button>`;
}

function renderSide(main, incidents, now) {
  const needs = needsYou(main.sites, now);
  $("needs").innerHTML = needs.length
    ? needs.map((n) => `<div class="item">${avatar(n.site, 40)}
        <div class="item-text"><div class="item-title">${e(n.title)}</div><div class="item-detail">${e(n.detail)}</div></div>
        <span class="time-pill num" style="background:${n.tone === "down" ? "var(--down)" : "var(--warn)"}">${e(n.pill)}</span></div>`).join("")
    : `<p class="calm">Nothing needs you. Every site is up and every certificate has time left.</p>`;

  const events = todayEvents(incidents, now).slice(0, 6);
  const look = { problem: ["!", "#ff9a6b"], good: ["↺", "#f2c25b"], alert: ["→", "#5ee0c8"] };
  $("today").innerHTML = events.length
    ? events.map((ev) => {
        const [glyph, color] = look[ev.kind];
        return `<div class="item"><span class="icon" aria-hidden="true" style="color:${color};background:${color}22">${glyph}</span>
          <div class="item-text"><div class="item-title">${e(ev.title)}</div><div class="item-detail">${e(ev.detail)}</div></div>
          <span class="time-pill num">${clock(ev.at)}</span></div>`;
      }).join("")
    : `<p class="calm">A quiet day so far.</p>`;

  $("uptime-number").textContent = formatPercent(main.summary.uptime_percent);
  $("uptime-label").textContent = `uptime across your sites, ${{ Days: "last 24 hours", Weeks: "last 7 days", Months: "last 30 days" }[state.view]}`;
}

// --- Interaction --------------------------------------------------------------

document.querySelector(".views").addEventListener("click", (event) => {
  const view = event.target.closest("button")?.dataset.view;
  if (!view || view === state.view) return;
  state.view = view;
  state.dayBack = 0;
  load().catch(failed);
});
$("days").addEventListener("click", (event) => {
  const back = event.target.closest("button")?.dataset.back;
  if (back === undefined) return;
  state.dayBack = Number(back);
  load().catch(failed);
});
$("cards").addEventListener("click", (event) => {
  if (event.target.closest("[data-action=add]")) {
    $("add-error").textContent = data.isDemo ? "This is a demo with recorded data: adding sites is off." : "";
    $("add-dialog").showModal();
  }
});
$("add-cancel").addEventListener("click", () => $("add-dialog").close());
$("add-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  try {
    await data.addSite(form.name.value.trim(), form.url.value.trim());
    form.reset();
    $("add-dialog").close();
    await load();
  } catch (error) {
    $("add-error").textContent = error.message;
  }
});

function failed(error) {
  if (error instanceof data.SignedOut) return showSignIn();
  $("refreshed").textContent = `Couldn't refresh: ${error.message}. Trying again in a minute.`;
}

async function start() {
  $("signin").hidden = true;
  $("app").hidden = false;
  await load().catch(failed);
}

// Refresh every minute while the page is visible.
setInterval(() => {
  if (!document.hidden && !$("app").hidden && !data.isDemo) load().catch(failed);
}, REFRESH_MS);

(async () => {
  if (await data.refresh()) start();
  else showSignIn();
})();
