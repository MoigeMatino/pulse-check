// A snapshot of one moment (#218): click a graph, or a bar in its checks
// strip, and a drawer opens from the right with that slice's numbers, its
// checks and what happened. Earlier and Later step a slice at a time.

import { isDemo } from "./data.js";
import { clock, escapeHtml as e, PHASES } from "./lib.js";
import { $, pinSlice } from "./ui.js";

const drawer = () => $("snapshot");
let current = null; // { area, count, index, load, render, opener }
let asked = 0; // the latest request, so a slow answer can't replace a newer one

/** Open (or move) the drawer to slice `index`. `load(i)` resolves to the
 * slice's model; `render(model)` gives the drawer's body. */
export function openSnapshot({ area, count, index, load, render }) {
  const opener = current?.opener ?? document.activeElement;
  current = { area, count, index, load, render, opener };
  drawer().hidden = false;
  document.body.classList.add("snapshot-open");
  show(index);
  $("snapshot-title").focus();
}

export function closeSnapshot() {
  if (!current) return;
  const { area, opener } = current;
  pinSlice(area, null);
  current = null;
  asked += 1;
  drawer().hidden = true;
  document.body.classList.remove("snapshot-open");
  if (opener?.isConnected) opener.focus();
}

async function show(index) {
  const c = current;
  c.index = Math.min(c.count - 1, Math.max(0, index));
  pinSlice(c.area, c.index, c.count);
  $("snapshot-earlier").disabled = c.index === 0;
  $("snapshot-later").disabled = c.index === c.count - 1;
  $("snapshot-body").setAttribute("aria-busy", "true");
  const mine = ++asked;
  try {
    const model = await c.load(c.index);
    if (mine !== asked) return;
    $("snapshot-title").textContent = model.title;
    $("snapshot-day").textContent = model.from.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
    $("snapshot-body").innerHTML = statsHtml(model.stats) + c.render(model)
      + (model.note ? `<p class="muted small">${e(model.note)}</p>` : "");
  } catch (error) {
    if (mine !== asked) return;
    $("snapshot-body").innerHTML = `<p class="t-down">Couldn't load this snapshot: ${e(error.message)}</p>`;
  } finally {
    if (mine === asked) $("snapshot-body").removeAttribute("aria-busy");
  }
}

let setUp = false;
export function setUpSnapshot() {
  if (setUp) return; // start() runs again after signing in again
  setUp = true;
  $("snapshot-close").addEventListener("click", closeSnapshot);
  $("snapshot-earlier").addEventListener("click", () => current && show(current.index - 1));
  $("snapshot-later").addEventListener("click", () => current && show(current.index + 1));
  document.addEventListener("keydown", (event) => event.key === "Escape" && current && closeSnapshot());
  window.addEventListener("hashchange", closeSnapshot);
}

const statsHtml = (stats) => `<div class="snap-stats">${stats.map((s) =>
  `<div class="stat"><div class="muted small">${e(s.label)}</div><div class="stat-value num ${s.tone ? `t-${s.tone}` : ""}">${e(s.value)}</div></div>`).join("")}</div>`;

const swatch = (color) => (color ? `<i class="swatch" style="background:${e(color)}"></i>` : "");
// When the demo has no checks for a slice that had some: it keeps a day only.
const demoGap = (missing) => (missing && isDemo ? `<p class="muted small">The demo keeps each check for the last day only.</p>` : "");

/** The overview's snapshot: each site, the failed checks, what happened. */
export function overviewBody(m) {
  const failedTotal = Number(m.stats[1].value);
  return `<h3 class="snap-h">Each site</h3>
    <table class="snap-table"><tbody>${m.sites.map((s) => `<tr>
      <td><a href="${e(s.href)}">${swatch(s.color)}${e(s.name)}</a></td>
      <td class="num ${s.tone === "warn" ? "t-warn" : ""}">${e(s.text)}</td>
      <td class="num ${s.checksTone ? `t-${s.checksTone}` : "muted"}">${e(s.checks)}</td></tr>`).join("")}</tbody></table>
    <h3 class="snap-h">Failed checks</h3>
    ${m.failed.length
    ? `<ul class="snap-list">${m.failed.map((f) => `<li><span class="num muted">${e(clock(f.at))}</span>
        <span>${swatch(f.color)}<b>${e(f.site)}</b> ${e(f.result)}</span></li>`).join("")}</ul>`
    : failedTotal ? demoGap(true) : `<p class="calm small">None: every check answered.</p>`}
    <h3 class="snap-h">What happened</h3>
    ${m.events.length
    ? `<ul class="snap-list">${m.events.map((ev) => `<li><span class="num muted">${e(clock(ev.at))}</span>
        <span>${e(ev.title)}${ev.detail ? `<br><span class="muted small">${e(ev.detail)}</span>` : ""}</span></li>`).join("")}</ul>`
    : `<p class="muted small">No incidents began or ended, and no alerts went out.</p>`}`;
}

const SHADES = [0.2, 0.34, 0.55, 0.85]; // as the site graph's ribbons, in the same order

/** A site's snapshot: every check, one by one, with where its time went as a
 * small bar in the site's colour. */
export function siteBody(m, color) {
  if (!m.checks.length) return demoGap(Number(m.stats[0].value) > 0) || `<p class="muted small">No checks in this time.</p>`;
  const longest = Math.max(1, ...m.checks.map((c) => c.parts.reduce((n, p) => n + p.ms, 0)));
  return `<h3 class="snap-h">Each check</h3>
    <ul class="snap-list snap-checks">${m.checks.map((c) => {
    const bar = c.parts.map((p) => `<i style="width:${(p.ms / longest) * 100}%;background:${e(color)};opacity:${SHADES[PHASES.findIndex((ph) => ph.name === p.name)]}"
        title="${e(`${p.name} ${p.ms} ms`)}"></i>`).join("");
    const words = c.parts.map((p) => `${p.name} ${p.ms} ms`).join(", ");
    return `<li><span class="num muted">${e(clock(c.at))}</span>
      <span><span class="${c.tone ? `t-${c.tone}` : ""}">${e(c.result)}</span>
      ${bar ? `<span class="part-bar" role="img" aria-label="${e(words)}">${bar}</span>` : ""}</span></li>`;
  }).join("")}</ul>
    ${m.checks.some((c) => c.parts.length) ? `<p class="muted small">Each bar is one check's time: ${PHASES.map((p) => p.name.toLowerCase()).join(", ")}, lightest first.</p>` : ""}`;
}
