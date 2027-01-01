// Pieces the pages share: element lookup, site avatars, the response-time chart.

import { areaPath, chartPoints, clock, escapeHtml as e, failedSpans, niceMax, parseTime, smoothPath } from "./lib.js";

export const $ = (id) => document.getElementById(id);
export const TONE = { down: "#ff9a6b", recovering: "#f2c25b", refusing: "#f2c25b", waiting: "#9ca3a0", up: "#5ee0c8", paused: "#5b6260" };
export const RANGE = { Days: "24h", Weeks: "7d", Months: "30d" };
export const RANGE_WORDS = { Days: "the last 24 hours", Weeks: "the last 7 days", Months: "the last 30 days" };

export function avatar(site, size = 28) {
  const color = TONE[site.status] ?? TONE.up;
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
