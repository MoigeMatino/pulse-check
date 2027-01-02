// The app: signs in, follows the address (#/, #/sites/<id>, #/incidents,
// #/alerts), loads the data, draws the page, refreshes it every minute.
// Every value from the server that goes into HTML passes through escapeHtml.

import * as data from "./data.js";
import {
  certificateAnswer, certificateFacts, certificateRows, certificatesOff, certificateStats, certificatesWanted, certificateTimeline, clock, shorterCertificates, listWords, downtimeSummary, escapeHtml as e, forYourInformation, formatMs, formatPercent, needsYou,
  overviewSnapshot, overviewStatus,
  parseRoute, parseTime, recentWords, sparkline, speedStory, statusPill, usualHover, todayEvents, typicalSite, when,
  resetTokenFrom,
} from "./lib.js";
import {
  clearNewToken, renderAlerts, renderIncidents, renderSite, renderTokens, setupAlerts, setupExplain, setupSite,
  setupTokens,
} from "./pages.js";
import { $, avatar, drawCheckStrip, drawRibbons, RANGE, RANGE_WORDS, setHover, siteColor, statusBadge, useColors } from "./ui.js";
import { openSnapshot, overviewBody, setUpSnapshot } from "./snapshot.js";
import { beat, whileWaiting } from "./logo.js";
import { setupProfileMenu } from "./menu.js";

const REFRESH_MS = 60_000;
const SHORT_RANGE = { Days: "last 24 hours", Weeks: "last 7 days", Months: "last 30 days" };

const freshState = () => ({ view: "Days", loaded: null, route: parseRoute(""), incidentFilter: "ongoing", prefs: null, tokens: null });
// A reload while signed in keeps the address, so you stay where you were.
const state = { ...freshState(), route: parseRoute(location.hash) };

// --- Signing in ---------------------------------------------------------------

// One card, four uses: sign in, create an account, ask for a reset link, and
// choose a new password from that link.
const WELCOME = "See whether your sites are up, and hear when they aren't.";
const MODES = {
  signin: {
    title: "Sign in", intro: WELCOME, submit: "Sign in", fields: ["email", "password"],
    forgot: true, autocomplete: "current-password", next: ["New here? Create an account", "create"],
  },
  create: {
    title: "Create an account", intro: WELCOME, submit: "Create account", fields: ["email", "password"],
    hint: true, autocomplete: "new-password", next: ["Have an account? Sign in", "signin"],
  },
  forgot: {
    title: "Reset your password",
    intro: "Enter your account's email, and we'll send you a link to choose a new password.",
    submit: "Email me a link", fields: ["email"], next: ["Back to sign in", "signin"],
  },
  reset: {
    title: "Choose a new password",
    intro: "Pick a new password for your PulseCheck account. You'll sign in with it next.",
    submit: "Save new password", fields: ["password"], hint: true, autocomplete: "new-password",
    next: ["Back to sign in", "signin"],
  },
};
let mode = "signin";
let resetToken = null;

function setMode(next, notice = "") {
  mode = next;
  const m = MODES[mode];
  const form = $("signin-form");
  $("signin-title").textContent = m.title;
  $("signin-intro").textContent = m.intro;
  $("signin-submit").textContent = m.submit;
  $("email-field").hidden = !m.fields.includes("email");
  $("password-field").hidden = !m.fields.includes("password");
  $("signin-forgot").hidden = !m.forgot;
  $("password-hint").hidden = !m.hint;
  form.password.autocomplete = m.autocomplete ?? "current-password";
  $("signin-switch").textContent = m.next[0];
  $("signin-error").textContent = "";
  $("signin-notice").textContent = notice;
  form.password.value = "";
}

function showSignIn() {
  $("app").hidden = true;
  $("signin").hidden = false;
}
$("signin-switch").addEventListener("click", () => setMode(MODES[mode].next[1]));
$("signin-forgot").addEventListener("click", () => {
  const email = $("signin-form").email.value;
  setMode("forgot");
  $("signin-form").email.value = email;
  $("signin-form").email.focus();
});
$("signin-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const email = form.email.value.trim();
  const password = form.password.value;
  $("signin-error").textContent = "";
  $("signin-submit").disabled = true;
  try {
    if (mode === "forgot") {
      $("signin-notice").textContent = await data.askForReset(email);
      return;
    }
    if (mode === "reset") {
      await data.resetPassword(resetToken, password);
      resetToken = null;
      setMode("signin", "Password changed. Sign in with the new one.");
      return;
    }
    await whileWaiting((mode === "create" ? data.signUp : data.signIn)(email, password));
    form.reset();
    // Whoever signs in starts at the overview, with nothing kept from before:
    // the last address may be another account's site (#196).
    history.replaceState(null, "", location.pathname + location.search);
    Object.assign(state, freshState());
    clearNewToken();
    start();
  } catch (error) {
    $("signin-error").textContent = error.message;
  } finally {
    $("signin-submit").disabled = false;
  }
});
$("signout").addEventListener("click", async () => {
  if (data.isDemo) return ($("menu-note").textContent = "This is a demo: there's no one to sign out.");
  await data.signOut();
  // Start again from a clean page, so nothing from this account stays in the
  // tab: not the hidden pages, a new token on screen, or the address (#196).
  location.replace(location.pathname + location.search);
});

// --- Loading ------------------------------------------------------------------

/** Load what the current page needs and draw it. A refresh (`refreshing`)
 * leaves the alert settings form alone, so it never wipes what you're typing. */
async function load({ refreshing = false } = {}) {
  const route = state.route;
  const range = RANGE[state.view];
  // The logo beats while a page or range you asked for is loading (#216).
  const asked = Promise.all([data.dashboard(range), data.incidents(), data.me()]);
  const [main, incidents, me] = await (refreshing ? asked : whileWaiting(asked));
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
    if (route.page === "tokens" && !refreshing) state.tokens = await data.tokens();
    state.loaded = { main, incidents, me, now };
    return render(refreshing);
  }
  state.loaded = { main, incidents, me, now };
  render(refreshing);
}

// --- Drawing ------------------------------------------------------------------

function render(refreshing = false) {
  const { main, incidents, me, now } = state.loaded;
  const page = state.route.page;
  for (const section of document.querySelectorAll("[data-page]")) section.hidden = section.dataset.page !== page;
  for (const link of document.querySelectorAll("[data-nav]")) {
    if (link.dataset.nav === page || (page === "site" && link.dataset.nav === "overview")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  useColors(main.sites);
  renderTop(main, incidents, me, now);
  if (page === "overview") {
    renderStatus(main.sites, incidents, now);
    renderOverviewTiles(main);
    renderChart(main, incidents, now);
    renderCards(main.sites, now);
    renderSide(main, incidents, now);
  } else if (page === "site") {
    renderSite({ loaded: state.loaded, route: state.route, view: state.view });
  } else if (page === "incidents") {
    renderIncidents({ loaded: state.loaded, filter: state.incidentFilter });
  } else if (page === "alerts" && !refreshing) {
    renderAlerts({ loaded: state.loaded, prefs: state.prefs });
  } else if (page === "certificates") {
    renderCertificates(main.sites, now);
  } else if (page === "tokens" && !refreshing) {
    renderTokens({ tokens: state.tokens, now }); // the demo's clock in the demo (#202)
  }
  if (page !== "tokens") clearNewToken();
  const site = page === "site" && main.sites.find((s) => s.id === state.route.id);
  document.title = {
    overview: "PulseCheck", incidents: "Incidents · PulseCheck", alerts: "Alerts · PulseCheck",
    tokens: "Access tokens · PulseCheck", certificates: "Certificates · PulseCheck",
  }[page]
    ?? (site ? `${site.name} · PulseCheck` : "PulseCheck");
  $("refreshed").textContent = data.isDemo ? "" : `Updated ${clock(now)} · refreshes every minute`;
}


function renderTop(main, incidents, me, now) {
  const s = main.summary;
  $("account-email").textContent = me.email;
  $("account-initial").textContent = me.email.slice(0, 1).toUpperCase();
  const sentToday = todayEvents(incidents, now).filter((ev) => ev.kind === "alert").length;
  $("alerts-today").textContent = sentToday ? `${sentToday} alert${sentToday > 1 ? "s" : ""} sent today` : "No alerts today";
  // Each badge says what it counts, to a screen reader as well.
  const badge = (id, count, words) => {
    $(id).hidden = !count;
    $(id).textContent = count || "";
    $(id).setAttribute("aria-label", count ? words : "");
  };
  badge("nav-badge", s.open_incidents, `${s.open_incidents} ongoing`);
  const wanted = certificatesWanted(main.sites);
  badge("cert-badge", wanted, `${wanted} need${wanted === 1 ? "s" : ""} you`);
  $("demo-note").hidden = !data.isDemo;
}

/** Stat tiles (#211): a label, a big number, and a line under it. */
function tiles(list) {
  return list.map((t) => `<div class="tile${t.tone ? ` t-${t.tone}` : ""}">
      <div class="tile-label">${e(t.label)}</div>
      <div class="tile-value num">${e(t.value)}</div>
      <div class="tile-detail">${e(t.detail ?? "")}</div></div>`).join("");
}

function renderOverviewTiles(main) {
  const s = main.summary;
  const watched = s.sites - s.by_status.paused; // settling sites are answering: they count as up
  const up = s.by_status.up + s.by_status.recovering;
  const down = s.by_status.down, refusing = s.by_status.refusing ?? 0;
  const span = SHORT_RANGE[state.view];
  $("overview-tiles").innerHTML = s.sites ? tiles([
    { label: "Sites up", value: `${up} of ${watched}`,
      detail: [down && `${down} down`, refusing && `${refusing} refusing checks`, s.by_status.paused && `${s.by_status.paused} paused`].filter(Boolean).join(" · ") || "All answering",
      tone: down ? "down" : refusing ? "warn" : "ok" },
    { label: "Uptime", value: formatPercent(s.uptime_percent), detail: span },
    { label: "Typical answer", value: formatMs(typicalSite(main.sites)), detail: "the middle site's median" },
    { label: "Checks", value: s.checks.toLocaleString(), detail: span },
  ]) : "";
}

/** A sentence, then an optional link: used for the answers on the overview. */
function sentence({ head, body, href, link }) {
  const go = href ? ` <a class="go" href="${e(href)}">${e(link)}</a>` : "";
  return `<b>${e(head)}</b> <span>${e(body)}</span>${go}`;
}

function renderStatus(sites, incidents, now) {
  const status = overviewStatus(sites, incidents, now);
  $("status").hidden = !status;
  if (!status) return;
  $("status-head").textContent = status.head;
  $("status-body").innerHTML = `${e(status.body)}${status.href ? ` <a class="go" href="${e(status.href)}">${e(status.link)}</a>` : ""}`;
}

function renderChart(chart, incidents, now) {
  const view = state.view;
  for (const button of document.querySelectorAll(".views button")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  const s = chart.summary;
  $("chart-scope").textContent = RANGE_WORDS[view];

  drawRibbons(
    { svg: $("chart"), yLabels: $("y-labels"), xLabels: $("x-labels") },
    {
      sites: chart.sites, start: chart.start, end: chart.end, view,
      label: `One ribbon per site, as thick as its time to answer against its usual, ${RANGE_WORDS[view]}`,
    }
  );
  // A click on the graph or its checks strip opens that time's snapshot (#218).
  const area = $("chart-area"), seconds = chart.bucket_seconds;
  const pick = (index) => openSnapshot({
    area, count: s.series.length, index, render: overviewBody,
    load: async (i) => {
      const from = parseTime(s.series[i].start), to = new Date(+from + seconds * 1000);
      const found = await data.checks(from, to);
      return overviewSnapshot({ sites: chart.sites, i, seconds, view, checks: found.checks, incidents, truncated: found.truncated });
    },
  });
  drawCheckStrip($("chart-checks"), s.series, pick);
  setHover(area, s.series.length, (i) => usualHover(chart.sites, i, s.series, seconds, view), pick);

  // Under the chart, in words: is any site slower than usual, and where did the downtime go?
  const speed = speedStory(chart.sites, view);
  const down = downtimeSummary(incidents, chart.start, chart.end, view, now);
  $("summary").innerHTML = [speed, down].filter(Boolean).map((line) => `<p>${sentence(line)}</p>`).join("");
}

// The Certificates page (#206, restructured in #211): the answer, four numbers,
// the timeline, a notice about shorter certificates, then one table.
function renderCertificates(sites, now) {
  const rows = certificateRows(sites);
  const off = certificatesOff(sites);
  $("certs-empty").hidden = Boolean(rows.length || off.length);
  $("certs-content").hidden = !rows.length && !off.length;
  $("certs-off").textContent = off.length ? `Certificate checks are off for ${listWords(off)}. Turn them on from the site's page.` : "";
  const siteLink = (site) => `<a href="#/sites/${encodeURIComponent(site.id)}">${e(site.name)}</a>`;

  const answer = certificateAnswer(sites, now);
  $("cert-answer").hidden = !answer;
  $("cert-answer").className = `cert-answer t-${answer?.tone === "calm" ? "ok" : answer?.tone ?? "ok"}`;
  $("cert-answer").innerHTML = answer ? `<i aria-hidden="true"></i><div><b>${e(answer.title)}</b>
      ${answer.detail ? `<span class="muted">${e(answer.detail.replace(/ PulseCheck checks each certificate.*$/, ""))}</span>` : ""}</div>` : "";

  const stats = certificateStats(sites, now);
  $("cert-tiles").innerHTML = stats ? tiles([
    { label: "Need you", ...stats.wanted },
    { label: "Next to expire", ...stats.next },
    { label: "Renewals, past year", ...stats.renewals },
    { label: "Without a valid certificate", ...stats.invalid },
  ]) : "";

  const drawn = certificateTimeline(sites, now);
  $("timeline-section").hidden = !drawn;
  if (drawn) {
    const pct = (v) => `${(v * 100).toFixed(2)}%`;
    // The site's own colour; orange and red only for a certificate that needs a look.
    const colorOf = (row) => (row.tone === "warn" ? "var(--warn)" : row.tone === "down" ? "var(--down)" : siteColor(row.site));
    $("cert-timeline").innerHTML = `
      <div class="tl-over" aria-hidden="true"><i class="tl-today" style="left:${pct(drawn.today)}"><span>today</span></i></div>
      ${drawn.rows.map((row) => `<div class="tl-row">
        <span class="tl-name"><i class="dot" style="background:${siteColor(row.site)}" aria-hidden="true"></i>${siteLink(row.site)}</span>
        <div class="tl-track" role="img" aria-label="${e(`${row.site.name}: ${row.note}`)}">
          ${row.bars.map((bar) => `<i class="tl-bar${bar.current ? " current" : ""}" style="left:${pct(bar.from)};width:${pct(bar.to - bar.from)}${bar.current ? `;background:${colorOf(row)}` : ""}"></i>`).join("")}
          ${row.usualAt == null ? "" : `<i class="tl-usual" style="left:${pct(row.usualAt)}"></i>`}
        </div>
        <span class="tl-note num ${row.tone}">${e(row.note.split(" · ")[0])}</span></div>`).join("")}
      <div class="tl-row tl-axis-row" aria-hidden="true"><span></span>
        <div class="tl-axis">${drawn.months.map((m) => `<span style="left:${pct(m.at)}">${e(m.label)}</span>`).join("")}</div><span></span></div>`;
  }

  const heads = shorterCertificates(sites);
  $("cert-heads-up").hidden = !heads.length;
  $("cert-heads-up").innerHTML = heads.length
    ? `<b>Shorter certificates are coming.</b> ${heads.map((h) => e(h.text)).join(" ")}` : "";

  const facts = certificateFacts(sites, now);
  $("facts-section").hidden = !facts.length;
  const two = (main, sub) => `<div>${e(main)}</div>${sub ? `<div class="sub">${e(sub)}</div>` : ""}`;
  $("cert-facts").innerHTML = facts.map((f) => `<tr>
      <th scope="row"><div class="site-cell">${avatar(f.site, 24)}<div>${siteLink(f.site)}${f.names ? `<div class="sub">${e(f.names)}</div>` : ""}</div></div></th>
      <td data-label="Status"><span class="status s-${f.status.tone}"><i aria-hidden="true"></i>${e(f.status.word)}</span>
        ${f.invalid !== "Never" ? `<div class="sub">Not valid ${e(f.invalid.toLowerCase())} in the past year</div>` : ""}</td>
      <td data-label="Expires" class="num">${two(f.expires.date, f.expires.left)}</td>
      <td data-label="Next renewal">${two(f.next, f.renewed)}</td>
      <td data-label="Issuer">${two(f.issuer, f.connection)}</td>
      <td data-label="Lasts" class="num">${e(f.lasts)}</td></tr>`).join("");
}

function renderCards(sites, now) {
  const watched = sites.filter((site) => site.status !== "paused");
  const paused = sites.filter((site) => site.status === "paused");
  $("paused").innerHTML = paused.map((site) => `<div class="paused-line">${avatar(site, 32)}
      <p class="item-text"><a class="item-title card-link inline" href="#/sites/${encodeURIComponent(site.id)}">${e(site.name)}</a>
        <span>is paused. Nothing is being checked.</span></p>
      <button type="button" class="ghost" data-resume="${e(site.id)}">Resume checks</button></div>`).join("");
  if (!watched.length) {
    $("cards").innerHTML = `<p class="empty">${paused.length ? "Every site is paused." : "No sites yet. Add one with the button above, and its first check runs within 5 minutes."}</p>`;
    return;
  }
  $("cards").innerHTML = watched.map((site) => {
    const color = siteColor(site); // its own colour, whatever its status (#211)
    const graph = sparkline(site.series);
    const graphLabel = graph
      ? `${site.name}: response time ${RANGE_WORDS[state.view]}, between ${graph.low} and ${graph.high} ms${site.series.some((p) => p.failed) ? ", with gaps where checks failed" : ""}`
      : "";
    const recent = site.recent_checks;
    const last = site.last_checked
      ? `Last check ${when(site.last_checked, now)} · ${site.last_error ? e(site.last_error) : "answered fine"}`
      : "Waiting for the first check";
    const c = site.certificate;
    const cert = c.valid === false ? "invalid" : c.days_left != null ? `${c.days_left} d` : "—";
    const certTone = c.valid === false ? " t-down" : c.days_left != null && c.days_left <= (c.warning_days ?? 14) ? " t-warn" : "";
    return `<article class="card${site.status === "down" ? " is-down" : ""}">
      <div class="card-head">${avatar(site, 44)}<div><a class="card-name card-link" href="#/sites/${encodeURIComponent(site.id)}">${e(site.name)}</a>
        ${statusBadge(site.status, statusPill(site, now))}</div></div>
      <div class="facts"><span><span>Uptime</span> <b class="num">${formatPercent(site.uptime_percent)}</b></span>
        <span><span>Typical</span> <b class="num">${formatMs(site.response_ms_p50)}</b></span>
        <span><span>Certificate</span> <b class="num${certTone}">${cert}</b></span></div>
      <div class="spark-head"><span>Response time, ${e(SHORT_RANGE[state.view])}</span><span class="num">${graph ? `${graph.low}–${graph.high} ms` : ""}</span></div>
      ${graph
        ? `<svg class="spark" viewBox="0 0 270 56" preserveAspectRatio="none" role="img" aria-label="${e(graphLabel)}">
            <path d="${graph.area}" fill="${color}" opacity="0.16"></path>
            <path d="${graph.line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"></path></svg>`
        : `<div class="spark-empty">No answers to draw yet</div>`}
      <div class="rule"></div>
      <div class="last">${last}</div>
      <div class="recent${recent.some((ok) => !ok) ? " has-failed" : ""}">${e(recentWords(recent, site.status === "refusing"))}</div>
      <div class="card-foot"><span>${e(site.url.replace(/^https?:\/\//, ""))}</span></div>
    </article>`;
  }).join("") + addCard();
}

// With no sites, the empty grid offers one; otherwise the button by the heading does.
function addCard() {
  return "";
}

function renderSide(main, incidents, now) {
  const needs = needsYou(main.sites, now);
  $("needs").innerHTML = needs.length
    ? needs.map((n) => `<div class="item">${avatar(n.site, 40)}
        <div class="item-text"><a class="item-title card-link" href="${n.href ?? `#/sites/${encodeURIComponent(n.site.id)}`}">${e(n.title)}</a><div class="item-detail">${e(n.detail)}</div></div>
        <span class="time-pill num t-${n.tone}">${e(n.pill)}</span></div>`).join("")
    : `<p class="calm">${main.sites.some((s) => s.status === "refusing")
        ? "Nothing needs you. Every certificate has time left."
        : "Nothing needs you. Every site is up and every certificate has time left."}</p>`;

  const fyi = forYourInformation(main.sites, now);
  $("fyi-section").hidden = !fyi.length;
  $("fyi").innerHTML = fyi.map((n) => `<div class="item">${avatar(n.site, 40)}
      <div class="item-text"><a class="item-title card-link" href="#/sites/${encodeURIComponent(n.site.id)}">${e(n.title)}</a><div class="item-detail">${e(n.detail)}</div></div>
      ${n.pill ? `<span class="time-pill num t-warn">${e(n.pill)}</span>` : ""}</div>`).join("");

  const events = todayEvents(incidents, now).slice(0, 6);
  // A quiet log: the time, a small mark for what kind of thing happened, the words.
  const look = { problem: ["!", "down"], good: ["↺", "ok"], alert: ["→", "calm"] };
  $("today").innerHTML = events.length
    ? `<ol class="log">${events.map((ev) => {
        const [glyph, tone] = look[ev.kind];
        return `<li><span class="log-time num">${clock(ev.at)}</span><span class="log-mark t-${tone}" aria-hidden="true">${glyph}</span>
          <div><div class="item-title">${e(ev.title)}</div><div class="item-detail">${e(ev.detail)}</div></div></li>`;
      }).join("")}</ol>`
    : `<p class="calm">A quiet day so far.</p>`;


}

// --- Interaction --------------------------------------------------------------

document.querySelector(".views").addEventListener("click", (event) => {
  const view = event.target.closest("button")?.dataset.view;
  if (!view || view === state.view) return;
  state.view = view;
  load().catch(failed);
});
$("paused").addEventListener("click", async (event) => {
  const id = event.target.closest("[data-resume]")?.dataset.resume;
  if (!id) return;
  $("paused-error").textContent = "";
  try {
    await data.updateSite(id, { is_active: true });
    await load();
  } catch (error) {
    $("paused-error").textContent = error.message;
  }
});
document.addEventListener("click", (event) => {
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
setupProfileMenu({
  changePassword: async () => {
    if (data.isDemo) return "This is a demo: passwords can't be changed.";
    return data.askForReset(state.loaded.me.email);
  },
});
setupTokens({
  reload: async () => {
    state.tokens = await data.tokens();
    renderTokens({ tokens: state.tokens, now: new Date() });
  },
});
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
  setUpSnapshot();
  $("signin").hidden = true;
  $("app").hidden = false;
  await load().then(beat, failed); // one beat to say hello (#216)
}

// Refresh every minute while the page is visible.
setInterval(() => {
  if (!document.hidden && !$("app").hidden && !data.isDemo) load({ refreshing: true }).then(beat, failed); // a beat: just checked
}, REFRESH_MS);

(async () => {
  // A link from a reset email: keep the token in memory and take it out of the
  // address bar and history, then ask for the new password.
  resetToken = resetTokenFrom(location.hash);
  if (resetToken) {
    history.replaceState(null, "", location.pathname + location.search);
    setMode("reset");
    return showSignIn();
  }
  if (await data.refresh()) start();
  else showSignIn();
})();
