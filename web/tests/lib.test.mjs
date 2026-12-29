// Run with: node --test web/tests
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  areaPath,
  chartPoints,
  dayChips,
  escapeHtml,
  failedSpans,
  formatPercent,
  lasted,
  needsYou,
  niceMax,
  parseTime,
  smoothPath,
  statusPill,
  todayEvents,
  when,
} from "../lib.js";

const NOW = new Date(2026, 11, 29, 14, 13); // local time, like a browser

test("site names can't inject HTML", () => {
  assert.equal(
    escapeHtml(`<img src=x onerror="alert('hi')">`),
    "&lt;img src=x onerror=&quot;alert(&#39;hi&#39;)&quot;&gt;"
  );
  assert.equal(escapeHtml(null), "");
});

test("durations read naturally", () => {
  const ago = (min) => new Date(NOW - min * 60000).toISOString();
  assert.equal(lasted(ago(12), NOW), "12 min");
  assert.equal(lasted(ago(60), NOW), "1 h");
  assert.equal(lasted(ago(185), NOW), "3 h 5 min");
  assert.equal(lasted(ago(14 * 1440 + 180), NOW), "14 d 3 h");
});

test("the status pill says how long", () => {
  const since = new Date(NOW - 12 * 60000).toISOString();
  assert.equal(statusPill({ status: "down", status_since: since }, NOW), "Down · 12 min");
  assert.equal(statusPill({ status: "paused", status_since: null }, NOW), "Paused");
  assert.equal(statusPill({ status: "waiting", status_since: since }, NOW), "First check soon");
});

test("percentages", () => {
  assert.equal(formatPercent(99.4167), "99.42%");
  assert.equal(formatPercent(100), "100%");
  assert.equal(formatPercent(null), "—");
});

test("the y axis tops out at a round number above the data", () => {
  assert.equal(niceMax([90, 180, null]), 200);
  assert.equal(niceMax([640]), 750);
  assert.equal(niceMax([]), 100);
});

test("a gap in the data breaks the line, never bridges it", () => {
  const series = [{ avg_ms: 100 }, { avg_ms: 200 }, { avg_ms: null }, { avg_ms: 100 }, { avg_ms: 100 }];
  const points = chartPoints(series, 400, 100, 200);
  assert.deepEqual(points[0], [0, 50]);
  assert.equal(points[2], null);
  const path = smoothPath(points);
  assert.equal(path.match(/M/g).length, 2); // two separate runs
  assert.ok(path.startsWith("M0 50C"));
  const area = areaPath(points, 100);
  assert.equal(area.match(/Z/g).length, 2);
  assert.ok(area.startsWith("M0 100L0 50C"));
});

test("a lone point still shows", () => {
  assert.equal(smoothPath([null, [50, 10], null]), "M48 10L52 10");
});

test("failed spans are runs of buckets where every check failed", () => {
  const p = (checks, failed) => ({ checks, failed });
  assert.deepEqual(failedSpans([p(2, 0), p(2, 2), p(1, 1), p(0, 0), p(3, 3), p(2, 1)]), [[1, 2], [4, 4]]);
});

test("day chips mark the worst incident of each day", () => {
  const at = (d, h) => new Date(2026, 11, d, h).toISOString();
  const chips = dayChips(
    [
      { kind: "ssl", started_at: at(22, 9) },
      { kind: "down", started_at: at(22, 10) },
      { kind: "ssl", started_at: at(26, 9) },
    ],
    NOW
  );
  assert.equal(chips.length, 13);
  assert.equal(chips[0].num, 17);
  assert.equal(chips[12].num, 29);
  assert.ok(chips[12].today);
  assert.equal(chips.find((c) => c.num === 22).incident, "down");
  assert.equal(chips.find((c) => c.num === 26).incident, "ssl");
  assert.equal(chips.find((c) => c.num === 27).incident, null);
});

test("today's events: problems, recoveries and alerts sent, newest first", () => {
  const at = (h, m) => new Date(2026, 11, 29, h, m).toISOString();
  const yesterday = new Date(2026, 11, 28, 23, 0).toISOString();
  const events = todayEvents(
    [
      {
        kind: "down", website_name: "Shop", started_at: at(14, 1), recovered_at: null,
        times_down: 1, last_error: "Answered with HTTP 503",
        alerts: [
          { channel: "email", kind: "down", status: "sent", sent_at: at(14, 6) },
          { channel: "slack", kind: "down", status: "failed", sent_at: null },
        ],
      },
      { kind: "down", website_name: "Blog", started_at: at(12, 52), recovered_at: at(13, 12), times_down: 2, alerts: [] },
      { kind: "down", website_name: "Old", started_at: yesterday, recovered_at: yesterday, times_down: 1, alerts: [] },
    ],
    NOW
  );
  assert.deepEqual(
    events.map((e) => e.title),
    ["Emailed you: Shop is down", "Shop stopped answering", "Blog is back up", "Blog stopped answering"]
  );
  assert.equal(events[2].detail, "Went down 2 times");
});

test("needs you: sites in trouble first, then certificates", () => {
  const since = new Date(NOW - 12 * 60000).toISOString();
  const cert = (over) => ({ valid: true, days_left: 90, warning_days: 30, error: null, ...over });
  const items = needsYou(
    [
      { name: "Shop", status: "down", status_since: since, last_error: "HTTP 503", certificate: cert() },
      { name: "Docs", status: "up", status_since: since, certificate: cert({ days_left: 12 }) },
      { name: "API", status: "up", status_since: since, certificate: cert() },
    ],
    NOW
  );
  assert.deepEqual(
    items.map((i) => [i.title, i.pill]),
    [["Shop is down", "12 min"], ["Docs certificate", "12 d"]]
  );
});

test("times without a zone are UTC, as the database stores them", () => {
  assert.equal(parseTime("2026-12-29T14:01:00").toISOString(), "2026-12-29T14:01:00.000Z");
  assert.equal(parseTime("2026-12-29T14:01:00+03:00").toISOString(), "2026-12-29T11:01:00.000Z");
  assert.equal(parseTime("2026-12-29T14:01:00.5Z").toISOString(), "2026-12-29T14:01:00.500Z");
  assert.equal(parseTime("2026-12-29T14:01:00.123456").toISOString(), "2026-12-29T14:01:00.123Z");
});

test("an earlier day's time carries its date", () => {
  const today = new Date(2026, 11, 29, 9, 5);
  const before = new Date(2026, 11, 2, 11, 56);
  assert.ok(!when(today, NOW).includes(","));
  assert.match(when(before, NOW), /\b2\b/); // the day of the month, in any locale order
  assert.match(when(before, NOW), /Dec/);
});
