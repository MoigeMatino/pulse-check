// Pieces the pages share: element lookup, site avatars, the response-time chart.

import {
  areaPath, bucketAt, chartPoints, clock, escapeHtml as e, failedSpans, hoverSentence, niceMax, parseTime, ribbonStack,
  siteColors, smoothPath, STATUS_COLORS, timesWords,
} from "./lib.js";

export const $ = (id) => document.getElementById(id);
// What each status looks like: Grafana's green, orange and red, grey when quiet.
const C = STATUS_COLORS;
export const TONE = { down: C.down, recovering: C.warn, refusing: C.warn, waiting: C.calm, up: C.ok, paused: "#6E6F7A" };
const TONE_NAME = { down: "down", recovering: "warn", refusing: "warn", waiting: "calm", up: "ok", paused: "calm" };
export const toneOf = (status) => TONE_NAME[status] ?? "calm";
export const RANGE = { Days: "24h", Weeks: "7d", Months: "30d" };
export const RANGE_WORDS = { Days: "the last 24 hours", Weeks: "the last 7 days", Months: "the last 30 days" };

// Each site's own colour (#211), worked out once per draw by useColors().
let colors = new Map();
export function useColors(sites) {
  colors = siteColors(sites);
}

/** A site's own colour, whatever its status: it says which site, never how it is. */
export function siteColor(site) {
  return colors.get(site.id) ?? "#5794F2";
}

/** A status as a coloured dot and words: colour is never the only signal. */
export function statusBadge(status, words) {
  return `<span class="status s-${toneOf(status)}"><i aria-hidden="true"></i>${e(words)}</span>`;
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

/** The overview graph (#208): one ribbon per site, touching, each as thick as
 * the site's time against its usual. Amber over a slow stretch, coral over a
 * failed one; the site's name at the end of its ribbon. */
export function drawRibbons({ svg, yLabels, xLabels, notes }, { sites, start, end, view, label }) {
  const W = 1000, H = 220;
  const { bands, height } = ribbonStack(sites);
  const top = Math.max(height, bands.length * 1.6); // room above a calm stack
  const count = Math.max(1, ...bands.map((b) => b.upper.length));
  const x = (i) => (count === 1 ? W / 2 : (i / (count - 1)) * W);
  const y = (v) => H - (v / top) * H;
  const edge = (values) => values.map((v, i) => [x(i), y(v)]);
  // A closed shape between two smooth edges: along the top, back along the bottom.
  const shape = (band) => `${smoothPath(edge(band.upper))}L${smoothPath(edge(band.lower).reverse()).slice(1)}Z`;
  // The stretches (slice ranges) where flags hold, widened half a slice each way.
  const spans = (flags) => failedSpans(flags.map((f) => ({ checks: 1, failed: f ? 1 : 0 })))
    .map(([a, b]) => `<rect x="${x(a) - W / count / 2}" y="0" width="${x(b) - x(a) + W / count}" height="${H}"></rect>`).join("");
  svg.innerHTML = bands.map((band, n) => {
    const color = siteColor(band.site);
    const d = shape(band);
    // Muted like the ribbons, with the bright edge doing the talking.
    const over = (flags, fill, id) => {
      const rects = spans(flags);
      return rects ? `<clipPath id="${id}-${n}">${rects}</clipPath>
        <path d="${d}" fill="${fill}" fill-opacity="0.5" clip-path="url(#${id}-${n})"></path>
        <path d="${smoothPath(edge(band.upper))}" fill="none" stroke="${fill}" stroke-width="2" clip-path="url(#${id}-${n})" vector-effect="non-scaling-stroke"></path>` : "";
    };
    return `<path d="${d}" fill="${color}" fill-opacity="0.42"></path>
      <path d="${smoothPath(edge(band.upper))}" fill="none" stroke="${color}" stroke-width="1.6" vector-effect="non-scaling-stroke"></path>
      ${over(band.unusual, C.warn, "slow")}${over(band.failed, C.down, "fail")}`;
  }).join("");

  // Each site's name at the end of its ribbon, level with its middle.
  notes.innerHTML = bands.map((band) => {
    const mid = (band.upper.at(-1) + band.lower.at(-1)) / 2;
    const slow = band.site.speed?.state === "unusual";
    return `<span class="ribbon-name${slow ? " slow" : ""}" style="top:${(y(mid) / H) * 100}%">${e(band.site.name)}</span>`;
  }).join("");

  const slow = bands.filter((b) => b.site.speed?.state === "unusual");
  svg.setAttribute("aria-label", `${label}. ` + (bands.length
    ? (slow.length
      ? `Slower than usual: ${slow.map((b) => `${b.site.name}, up to ${timesWords(b.site.speed.peak_ratio)}`).join("; ")}. `
      : "Every site was at its usual speed. ")
    : "No checks yet."));
  yLabels.innerHTML = "";
  const from = parseTime(start), to = parseTime(end);
  xLabels.innerHTML = Array.from({ length: 7 }, (_, i) =>
    `<span>${e(axisLabel(new Date(+from + ((to - from) * i) / 6), view))}</span>`).join("");
}

export function drawChart({ svg, yLabels, xLabels }, { series, dashed = [], start, end, view, label, color = "#5794F2" }) {
  const max = niceMax([...series, ...dashed].map((p) => p.avg_ms));
  const W = 1000, H = 220;
  const points = chartPoints(series, W, H, max);
  const width = W / Math.max(1, series.length - 1);
  const spans = failedSpans(series.map((p) => ({ checks: p.failed ? 1 : 0, failed: p.failed ? 1 : 0 })));
  // Half a slice either side of the failed points, kept inside the graph.
  const shading = spans.map(([a, b]) => {
    const from = Math.max(0, a * width - width / 2), to = Math.min(W, b * width + width / 2);
    return `<rect x="${from}" y="0" width="${to - from}" height="${H}" fill="${C.down}" opacity="0.18"></rect>`;
  }).join("");
  const grid = [0, 0.5, 1].map((t) => `<line x1="0" x2="${W}" y1="${t * H}" y2="${t * H}" stroke="#2c2f36" vector-effect="non-scaling-stroke"></line>`).join("");
  const fill = `fill-${svg.id}`;
  svg.innerHTML = `
    <defs><linearGradient id="${fill}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".30"></stop><stop offset="1" stop-color="${color}" stop-opacity=".03"></stop></linearGradient></defs>
    ${grid}${shading}
    <path d="${areaPath(points, H)}" fill="url(#${fill})"></path>
    <path d="${smoothPath(chartPoints(dashed, W, H, max))}" fill="none" stroke="#ccccdc" stroke-width="1.6" stroke-dasharray="6 6" opacity=".6" vector-effect="non-scaling-stroke"></path>
    <path d="${smoothPath(points)}" fill="none" stroke="${color}" stroke-width="2.5" vector-effect="non-scaling-stroke"></path>`;
  svg.closest("figure")?.style.setProperty("--site", color);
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
