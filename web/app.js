// The app: signs in, follows the address (#/, #/sites/<id>, #/incidents,
// #/alerts), loads the data, draws the page, refreshes it every minute.
// Every value from the server that goes into HTML passes through escapeHtml.

import * as data from "./data.js";
import {
  clock, dayChips, escapeHtml as e, formatMs, formatPercent, needsYou, parseRoute, parseTime,
  statusPill, todayEvents, when,
} from "./lib.js";
import { renderAlerts, renderIncidents, renderSite, setupAlerts, setupExplain, setupSite } from "./pages.js";
import { $, avatar, drawChart, RANGE, RANGE_WORDS, TONE } from "./ui.js";

const SPAN_MS = { Days: 864e5, Weeks: 7 * 864e5, Months: 30 * 864e5 };
const COMPARE = { Days: "the same hours a week earlier", Weeks: "the week before", Months: "the 30 days before" };
const REFRESH_MS = 60_000;

const state = { view: "Days", dayBack: 0, loaded: null, route: parseRoute(location.hash), incidentFilter: "ongoing", prefs: null };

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

/** Load what the current page needs and draw it. A refresh (`refreshing`)
 * leaves the alert settings form alone, so it never wipes what you're typing. */
async function load({ refreshing = false } = {}) {
  const route = state.route;
  const range = RANGE[state.view];
  const [main, incidents, me] = await Promise.all([data.dashboard(range), data.incidents(), data.me()]);
  // In the demo, "now" is the moment the data was recorded.
  const now = data.isDemo ? parseTime(main.generated_at) : new Date();
  if (route.page === "site") {
    const known = main.sites.some((site) => site.id === route.id);
    const failures = known ? await data.failedChecks(route.id, parseTime(main.start)) : null;
    state.loaded = { main, incidents, me, now, failures };
    return render(refreshing);
  }
  if (route.page !== "overview") {
    if (route.page === "alerts" && !refreshing) state.prefs = await data.preferences();
    state.loaded = { main, incidents, me, now };
    return render(refreshing);
  }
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
  render(refreshing);
}

// --- Drawing ------------------------------------------------------------------

function render(refreshing = false) {
  const { main, chart, compare, incidents, me, now } = state.loaded;
  const page = state.route.page;
  for (const section of document.querySelectorAll("[data-page]")) section.hidden = section.dataset.page !== page;
  for (const link of document.querySelectorAll("[data-nav]")) {
    if (link.dataset.nav === page || (page === "site" && link.dataset.nav === "overview")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  renderTop(main, incidents, me, now);
  if (page === "overview") {
    renderChart(chart, compare, incidents, now);
    renderCards(main.sites, now);
    renderSide(main, incidents, now);
  } else if (page === "site") {
    renderSite({ loaded: state.loaded, route: state.route, view: state.view });
  } else if (page === "incidents") {
    renderIncidents({ loaded: state.loaded, filter: state.incidentFilter });
  } else if (page === "alerts" && !refreshing) {
    renderAlerts({ loaded: state.loaded, prefs: state.prefs });
  }
  const site = page === "site" && main.sites.find((s) => s.id === state.route.id);
  document.title = { overview: "PulseCheck", incidents: "Incidents · PulseCheck", alerts: "Alerts · PulseCheck" }[page]
    ?? (site ? `${site.name} · PulseCheck` : "PulseCheck");
  $("refreshed").textContent = data.isDemo ? "" : `Updated ${clock(now)} · refreshes every minute`;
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
    : RANGE_WORDS[view];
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

  drawChart(
    { svg: $("chart"), yLabels: $("y-labels"), xLabels: $("x-labels") },
    {
      series: s.series, dashed: compare.summary.series, start: chart.start, end: chart.end, view,
      label: `Typical response time across your sites, ${ending}`,
    }
  );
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
      <div class="card-head">${avatar(site, 44)}<div><a class="card-name card-link" href="#/sites/${encodeURIComponent(site.id)}">${e(site.name)}</a>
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
        <div class="item-text"><a class="item-title card-link" href="#/sites/${encodeURIComponent(n.site.id)}">${e(n.title)}</a><div class="item-detail">${e(n.detail)}</div></div>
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

$("site-views").addEventListener("click", (event) => {
  const view = event.target.closest("button")?.dataset.view;
  if (!view || view === state.view) return;
  state.view = view;
  state.dayBack = 0;
  load().catch(failed);
});
$("incident-filter").addEventListener("click", (event) => {
  const filter = event.target.closest("button")?.dataset.filter;
  if (!filter) return;
  state.incidentFilter = filter;
  render();
});
setupSite({
  getSite: () => state.loaded.main.sites.find((site) => site.id === state.route.id),
  reload: () => load(),
  navigate: (hash) => (location.hash = hash),
});
setupExplain({ reload: () => load() });
setupAlerts({
  reloadPrefs: async () => {
    state.prefs = await data.preferences();
    renderAlerts({ loaded: state.loaded, prefs: state.prefs });
  },
});
window.addEventListener("hashchange", () => {
  state.route = parseRoute(location.hash);
  window.scrollTo(0, 0);
  if (!$("app").hidden) load().catch(failed);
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
  if (!document.hidden && !$("app").hidden && !data.isDemo) load({ refreshing: true }).catch(failed);
}, REFRESH_MS);

(async () => {
  if (await data.refresh()) start();
  else showSignIn();
})();
