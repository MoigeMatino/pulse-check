// Pieces the pages share: element lookup, site avatars, the response-time chart.

import {
  bucketAt, clock, escapeHtml as e, failedSpans, hoverSentence, niceMax, parseTime, phaseStack,
  ribbonStack, runs, siteColors, smoothPath, STATUS_COLORS, timesWords,
} from "./lib.js";

export const $ = (id) => document.getElementById(id);
// What each status looks like: aqua, amber and soft orange, grey when quiet.
const C = STATUS_COLORS;
export const TONE = { down: C.down, recovering: C.warn, refusing: C.warn, waiting: C.calm, up: C.ok, paused: "#5B6260" };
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
  return colors.get(site.id) ?? "#5EE0C8";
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
export function setHover(area, count, describe, pick = null) {
  area.hover = { count, describe, pick };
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
      info.rows.map((r) => `<div class="hover-row ${r.tone}"><span>${r.color ? `<i class="swatch" style="background:${e(r.color)}"></i>` : ""}${e(r.name)}</span><span class="num">${e(r.text)}</span></div>`).join("") +
      (info.note ? `<div class="hover-note">${e(info.note)}</div>` : "") +
      (area.hover.pick ? `<div class="hover-hint"><span class="by-pointer">Click</span><span class="by-touch">Tap again</span> for a snapshot of this time</div>` : "");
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
  svg.addEventListener("pointerdown", (event) => {
    area.tapWas = area.hoverIndex; // a first tap shows the box; a second opens the snapshot
    show(under(event));
  });
  // A click opens that time's snapshot (#218); so does Enter on the graph.
  svg.addEventListener("click", (event) => {
    const i = under(event);
    if (!area.hover.pick || (event.pointerType && event.pointerType !== "mouse" && area.tapWas !== i)) return;
    area.hover.pick(i);
  });
  // A mouse leaving hides the box; a finger lifting keeps it, until a tap elsewhere.
  svg.addEventListener("pointerleave", (event) => event.pointerType === "mouse" && hide());
  document.addEventListener("pointerdown", (event) => !area.contains(event.target) && hide());
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (event) => {
    const last = area.hover.count - 1, now = area.hoverIndex;
    const to = { ArrowLeft: (now ?? last + 1) - 1, ArrowRight: (now ?? -1) + 1, Home: 0, End: last }[event.key];
    if (event.key === "Escape") return hide();
    if (event.key === "Enter" && area.hover.pick && now != null) return area.hover.pick(now);
    if (to == null) return;
    event.preventDefault();
    show(to);
  });
}

/** Mark the slice a snapshot shows (#218), or none. */
export function pinSlice(area, i, count) {
  let pin = area.querySelector(".pin-line");
  if (!pin) {
    pin = Object.assign(document.createElement("div"), { className: "pin-line" });
    area.append(pin);
  }
  pin.hidden = i == null;
  if (i != null) pin.style.left = `${(count > 1 ? i / (count - 1) : 0.5) * 100}%`;
}

/** The checks, a strip under a graph (#203, on the overview since #218): one
 * bar per slice, centred under its point, grey when every check answered,
 * amber when some failed, orange when none did. A click on a bar calls
 * `pick` with its slice. */
export function drawCheckStrip(strip, series, pick = null) {
  const W = 1000, count = Math.max(1, series.length);
  const x = (i) => (count === 1 ? W / 2 : (i / (count - 1)) * W);
  // Narrow enough that the end bars, held inside the frame, don't cover their neighbours.
  const bar = (count === 1 ? W : W / (count - 1)) * 0.62;
  strip.innerHTML = series.map((p, i) => {
    if (!p.checks) return "";
    const fill = !p.failed ? "#343a38" : p.failed === p.checks ? C.down : C.warn;
    const left = Math.min(W - bar, Math.max(0, x(i) - bar / 2));
    return `<rect x="${left}" y="0" width="${bar}" height="12" rx="1.5" fill="${fill}"></rect>`;
  }).join("");
  strip.classList.toggle("pickable", Boolean(pick));
  strip.onclick = pick && ((event) => {
    const r = strip.getBoundingClientRect();
    pick(bucketAt((event.clientX - r.left) / r.width, count));
  });
}

/** The overview graph (#208): one ribbon per site, touching, each as thick as
 * the site's time against its usual. Amber over a slow stretch, coral over a
 * The hover names each colour's site (#216); failures are on each site's page. */
export function drawRibbons({ svg, yLabels, xLabels }, { sites, start, end, view, label }) {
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
      ${over(band.unusual, C.warn, "slow")}`;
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

/** A site's response-time graph (#203): where its checks' time went, as
 * touching ribbons in shades of the site's colour, connecting at the bottom.
 * Slices not split into parts (older checks, pings) show their typical time as
 * one plain band. Failed checks get their own strip underneath. */
export function drawPhases({ svg, yLabels, xLabels, legend, strip }, { series, start, end, view, label, color, pick = null }) {
  const W = 1000, H = 220;
  const { bands, whole, height, measured } = phaseStack(series);
  const max = niceMax([height]);
  const count = Math.max(1, series.length);
  const x = (i) => (count === 1 ? W / 2 : (i / (count - 1)) * W);
  const y = (v) => H - (v / max) * H;
  const edge = (values, [a, b]) => values.slice(a, b + 1).map((v, i) => [x(a + i), y(v)]);
  const ribbon = (upper, lower, run, opacity) => {
    const top = smoothPath(edge(upper, run));
    const bottom = lower ? smoothPath(edge(lower, run).reverse()).slice(1) : `${x(run[1])},${H}L${x(run[0])},${H}`;
    return `<path d="${top}L${bottom}Z" fill="${color}" fill-opacity="${opacity}"></path>
      <path d="${top}" fill="none" stroke="${color}" stroke-opacity="${Math.min(1, opacity + 0.3)}" stroke-width="1.4" vector-effect="non-scaling-stroke"></path>`;
  };
  const OPACITY = [0.2, 0.34, 0.55, 0.85];
  const stretches = runs(series.map((p) => (p.phases ? 1 : null)));
  const grid = [0, 0.5, 1].map((t) => `<line x1="0" x2="${W}" y1="${t * H}" y2="${t * H}" stroke="#22262a" vector-effect="non-scaling-stroke"></line>`).join("");
  svg.innerHTML = grid
    + runs(whole).map((run) => ribbon(whole, null, run, 0.22)).join("")
    + bands.map((band, n) => stretches.map((run) => ribbon(band.upper, band.lower, run, OPACITY[n] ?? 0.5)).join("")).join("");
  svg.closest("figure")?.style.setProperty("--site", color);

  // A swatch per phase, top of the stack first, as on the graph.
  const key = (opacity, words) => `<span><i class="key-phase" style="background:${color};opacity:${opacity}"></i> ${e(words)}</span>`;
  legend.innerHTML = [...bands].reverse().map((band) => key(OPACITY[bands.indexOf(band)] + 0.1, band.phase.name)).join("")
    + (whole.some((v) => v != null) ? key(0.3, "not split into parts") : "");

  drawCheckStrip(strip, series, pick);

  svg.setAttribute("aria-label", `${label}, on a scale up to ${max} ms. ` + (measured
    ? bands.map((b) => {
      const values = series.map((p) => p.phases?.[b.phase.key]).filter((v) => v != null).sort((p, q) => p - q);
      return `${b.phase.name} typically ${values[Math.floor((values.length - 1) / 2)]} ms`;
    }).join(", ") + "."
    : "Not split into parts yet."));
  yLabels.innerHTML = `<span>${max} ms</span><span>${max / 2} ms</span><span>0</span>`;
  const from = parseTime(start), to = parseTime(end);
  xLabels.innerHTML = Array.from({ length: 7 }, (_, i) =>
    `<span>${e(axisLabel(new Date(+from + ((to - from) * i) / 6), view))}</span>`).join("");
}
