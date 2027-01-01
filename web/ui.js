// Pieces the pages share: element lookup, site avatars, the response-time chart.

import {
  areaPath, bucketAt, chartPoints, clock, escapeHtml as e, failedSpans, hoverSentence, niceMax, parseTime, ratioTicks,
  ratioTop, smoothPath, timesWords, upShades,
} from "./lib.js";

export const $ = (id) => document.getElementById(id);
export const TONE = { down: "#ff9a6b", recovering: "#f2c25b", refusing: "#f2c25b", waiting: "#9ca3a0", up: "#5ee0c8", paused: "#5b6260" };
export const RANGE = { Days: "24h", Weeks: "7d", Months: "30d" };
export const RANGE_WORDS = { Days: "the last 24 hours", Weeks: "the last 7 days", Months: "the last 30 days" };

// Each site's shade of "up" (#198), worked out once per draw by useShades().
let shades = new Map();
export function useShades(sites) {
  shades = upShades(sites);
}

/** A site's own colour: its shade while it's up; otherwise what its status
 * means (coral down, amber settling or refusing, grey waiting or paused). */
export function siteColor(site) {
  return site.status === "up" ? shades.get(site.id) ?? TONE.up : TONE[site.status] ?? TONE.up;
}

/** A site's own colour whatever its status: for rows that tell sites apart,
 * where amber and coral mean something else (the certificate timeline, #206). */
export function siteShade(site) {
  return shades.get(site.id) ?? TONE.up;
}

export function avatar(site, size = 28) {
  const color = siteColor(site);
  return `<span class="avatar" style="width:${size}px;height:${size}px;font-size:${Math.round(size * 0.4)}px;background:${color}">${e(site.name.slice(0, 1).toUpperCase())}</span>`;
}

function axisLabel(date, view) {
  if (view === "Days") return clock(date);
  if (view === "Weeks") return date.toLocaleDateString([], { weekday: "short", day: "numeric" });
  return date.toLocaleDateString([], { day: "numeric", month: "short" });
}

/** Draw a response-time chart: `series` as the solid line and shaded area,
 * `dashed` (bucket values in avg_ms) as a faint dashed line, buckets with
 * failed checks shaded. Returns the y-axis top. */
/** Hover, tap or the arrow keys over a graph show the values of the time slice
 * under them (#195). Call it on every draw: the listeners are added once and
 * read the latest data, so the minute's refresh keeps an open box current.
 * `describe(i)` gives { title, rows: [{ name, text, tone }], note }. */
export function setHover(area, count, describe) {
  area.hover = { count, describe };
  if (area.hoverShow) return area.hoverShow(area.hoverIndex);
  const svg = area.querySelector("svg");
  const line = Object.assign(document.createElement("div"), { className: "hover-line", hidden: true });
  const box = Object.assign(document.createElement("div"), { className: "hover-box", hidden: true });
  const live = Object.assign(document.createElement("div"), { className: "visually-hidden" });
  live.setAttribute("aria-live", "polite");
  area.append(line, box, live);
  svg.tabIndex = 0;

  const hide = () => {
    line.hidden = box.hidden = true;
    live.textContent = "";
    area.hoverIndex = null;
  };
  const show = (i) => {
    const { count, describe } = area.hover;
    if (i == null || !count) return hide();
    i = Math.min(count - 1, Math.max(0, i));
    area.hoverIndex = i;
    const info = describe(i);
    const x = count > 1 ? i / (count - 1) : 0.5;
    line.style.left = `${x * 100}%`;
    box.innerHTML = `<div class="hover-title">${e(info.title)}</div>` +
      info.rows.map((r) => `<div class="hover-row ${r.tone}"><span>${e(r.name)}</span><span class="num">${e(r.text)}</span></div>`).join("") +
      (info.note ? `<div class="hover-note">${e(info.note)}</div>` : "");
    // Beside the line, on whichever side keeps the box inside the graph.
    box.style.left = x > 0.55 ? "" : `calc(${x * 100}% + 12px)`;
    box.style.right = x > 0.55 ? `calc(${(1 - x) * 100}% + 12px)` : "";
    line.hidden = box.hidden = false;
    live.textContent = hoverSentence(info);
  };
  area.hoverShow = show;

  const under = (event) => {
    const r = svg.getBoundingClientRect();
    return bucketAt((event.clientX - r.left) / r.width, area.hover.count);
  };
  svg.addEventListener("pointermove", (event) => show(under(event)));
  svg.addEventListener("pointerdown", (event) => show(under(event)));
  // A mouse leaving hides the box; a finger lifting keeps it, until a tap elsewhere.
  svg.addEventListener("pointerleave", (event) => event.pointerType === "mouse" && hide());
  document.addEventListener("pointerdown", (event) => !area.contains(event.target) && hide());
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (event) => {
    const last = area.hover.count - 1, now = area.hoverIndex;
    const to = { ArrowLeft: (now ?? last + 1) - 1, ArrowRight: (now ?? -1) + 1, Home: 0, End: last }[event.key];
    if (event.key === "Escape") return hide();
    if (to == null) return;
    event.preventDefault();
    show(to);
  });
}

/** The overview graph (#191): each site as a multiple of its own usual time to
 * answer. Sites at their usual are thin grey lines on "usual"; a site slower
 * than usual is amber and named at the end of its line. */
export function drawUsualChart({ svg, yLabels, xLabels, notes }, { sites, failed, start, end, view, label }) {
  const W = 1000, H = 220;
  const shown = sites.filter((s) => s.status !== "paused" && s.series.some((p) => p.ratio != null));
  const top = ratioTop(shown);
  const pointsOf = (site) => chartPoints(site.series.map((p) => ({ avg_ms: p.ratio })), W, H, top);
  const width = W / Math.max(1, failed.length - 1);
  const shading = failedSpans(failed.map((p) => ({ checks: p.failed ? 1 : 0, failed: p.failed ? 1 : 0 })))
    .map(([a, b]) => `<rect x="${Math.max(0, a * width - width / 2)}" y="0" width="${(b - a + 1) * width}" height="${H}" fill="#ff9a6b" opacity="0.16"></rect>`).join("");
  const usualY = H - H / top;
  const ticks = ratioTicks(top);
  const guides = ticks.filter((t) => t.value !== 1).map((t) =>
    `<line x1="0" x2="${W}" y1="${H - (H * t.value) / top}" y2="${H - (H * t.value) / top}" stroke="#1d2123" vector-effect="non-scaling-stroke"></line>`).join("");
  const slow = shown.filter((s) => s.speed?.state === "unusual");
  const calm = shown.filter((s) => s.speed?.state !== "unusual");
  // Amber only where the site was slower than usual (#200), from the point
  // before, so the climb itself is amber.
  const slowStretch = (site) => {
    const points = pointsOf(site);
    const flagged = site.series.map((p) => Boolean(p.unusual));
    const keep = points.map((pt, i) => (flagged[i] || flagged[i + 1] ? pt : null));
    return `<path d="${smoothPath(keep)}" fill="none" stroke="#f2c25b" stroke-width="2.5" vector-effect="non-scaling-stroke"></path>`;
  };
  const path = (site, color, widthPx, opacity) =>
    `<path d="${smoothPath(pointsOf(site))}" fill="none" stroke="${color}" stroke-width="${widthPx}" opacity="${opacity}" vector-effect="non-scaling-stroke"></path>`;
  svg.innerHTML = `
    <line x1="0" x2="${W}" y1="${H}" y2="${H}" stroke="#1d2123" vector-effect="non-scaling-stroke"></line>
    ${guides}${shading}
    <line x1="0" x2="${W}" y1="${usualY}" y2="${usualY}" stroke="#9ca3a0" stroke-dasharray="5 6" opacity=".55" vector-effect="non-scaling-stroke"></line>
    ${calm.map((s) => path(s, "#8a918e", 1.5, 0.55)).join("")}
    ${slow.map((s) => path(s, "#c9cecb", 1.8, 0.8) + slowStretch(s)).join("")}`;

  // Names at the end of the slow sites' lines.
  const endOf = (site) => pointsOf(site).filter(Boolean).at(-1);
  notes.innerHTML = slow.map((site) => {
      const [x, y] = endOf(site);
      return `<span class="chart-note slow-note" style="left:${(x / W) * 100}%;top:${(y / H) * 100}%">${e(site.name)}</span>`;
    }).join("");

  svg.setAttribute("aria-label", `${label}, on a scale up to ${top} times usual. ` + (shown.length
    ? (slow.length
      ? `Slower than usual: ${slow.map((s) => `${s.name}, up to ${timesWords(s.speed.peak_ratio)}`).join("; ")}. `
      : "Every site was at its usual speed. ") + (calm.length && slow.length ? `${calm.length} other sites at their usual.` : "")
    : "Not enough history yet to know each site's usual speed."));
  // The scale in words, each label level with its value (#200).
  yLabels.classList.add("ticks");
  yLabels.innerHTML = ticks.map((t) =>
    `<span class="${t.value === 1 ? "usual-tick" : ""}" style="bottom:${(t.value / top) * 100}%">${t.label}</span>`).join("");
  const from = parseTime(start), to = parseTime(end);
  xLabels.innerHTML = Array.from({ length: 7 }, (_, i) =>
    `<span>${e(axisLabel(new Date(+from + ((to - from) * i) / 6), view))}</span>`).join("");
}

export function drawChart({ svg, yLabels, xLabels }, { series, dashed = [], start, end, view, label }) {
  const max = niceMax([...series, ...dashed].map((p) => p.avg_ms));
  const W = 1000, H = 220;
  const points = chartPoints(series, W, H, max);
  const width = W / Math.max(1, series.length - 1);
  const spans = failedSpans(series.map((p) => ({ checks: p.failed ? 1 : 0, failed: p.failed ? 1 : 0 })));
  const shading = spans.map(([a, b]) => `<rect x="${Math.max(0, a * width - width / 2)}" y="0" width="${(b - a + 1) * width}" height="${H}" fill="#ff9a6b" opacity="0.16"></rect>`).join("");
  const grid = [0, 0.5, 1].map((t) => `<line x1="0" x2="${W}" y1="${t * H}" y2="${t * H}" stroke="#1d2123" vector-effect="non-scaling-stroke"></line>`).join("");
  const fill = `fill-${svg.id}`;
  svg.innerHTML = `
    <defs><linearGradient id="${fill}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5ee0c8" stop-opacity=".30"></stop><stop offset="1" stop-color="#5ee0c8" stop-opacity=".03"></stop></linearGradient></defs>
    ${grid}${shading}
    <path d="${areaPath(points, H)}" fill="url(#${fill})"></path>
    <path d="${smoothPath(chartPoints(dashed, W, H, max))}" fill="none" stroke="#e9ece3" stroke-width="1.6" stroke-dasharray="6 6" opacity=".6" vector-effect="non-scaling-stroke"></path>
    <path d="${smoothPath(points)}" fill="none" stroke="#5ee0c8" stroke-width="2.5" vector-effect="non-scaling-stroke"></path>`;
  const failedBuckets = series.filter((p) => p.failed).length;
  svg.setAttribute("aria-label",
    `${label}, on a scale up to ${max} ms. ` +
    (failedBuckets ? `Checks failed in ${failedBuckets} of ${series.length} periods.` : "No checks failed."));
  yLabels.innerHTML = `<span>${max} ms</span><span>${max / 2} ms</span><span>0</span>`;
  const from = parseTime(start), to = parseTime(end);
  xLabels.innerHTML = Array.from({ length: 7 }, (_, i) =>
    `<span>${e(axisLabel(new Date(+from + ((to - from) * i) / 6), view))}</span>`).join("");
  return max;
}
