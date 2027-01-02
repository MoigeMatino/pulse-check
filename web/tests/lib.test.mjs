// Run with: node --test web/tests
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  areaPath,
  checkResult,
  incidentEvents,
  overviewSnapshot,
  siteSnapshot,
  chartPoints,
  downtimeSummary,
  minutesWords,
  overviewStatus,
  recentWords,
  sparkline,
  speedStory,
  ribbonThickness,
  ribbonStack,
  RIBBON_MAX,
  certificateAnswer,
  certificateStats,
  certificateStatus,
  certificateTimeline,
  shorterCertificates,
  certificateFacts,
  tlsWords,
  SITE_COLORS,
  PAUSED_COLOR,
  STATUS_COLORS,
  siteColors,
  contrastRatio,
  certificateRows,
  certificatesOff,
  certificatesWanted,
  renewalLines,
  bucketAt,
  bucketWords,
  usualHover,
  siteHover,
  phaseStack,
  runs,
  hoverSentence,
  clock,
  timesWords,
  escapeHtml,
  explanationView,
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
  resetTokenFrom,
  forYourInformation,
  refusingNote,
  mcpCommand,
  roughly,
  parseRoute as route,
  tokenLine,
  visibleTokens,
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

const site = (name, status, extra = {}) => ({
  id: name.toLowerCase(), name, status, status_since: new Date(2026, 11, 29, 14, 1).toISOString(),
  last_error: null, response_ms_p50: 100, ...extra,
});

test("the overview leads with the site that's down", () => {
  const sites = [site("Shop", "down", { last_error: "HTTP 503" }), site("Blog", "recovering"), site("Docs", "up"), site("Old", "paused")];
  const incidents = [{ website_id: "shop", kind: "down", state: "open",
    alerts: [{ status: "sent", kind: "down", channel: "email", sent_at: new Date(2026, 11, 29, 14, 6).toISOString() }] }];
  const status = overviewStatus(sites, incidents, NOW);
  assert.equal(status.head, "Shop is down. Your other 2 sites are answering.");
  assert.match(status.body, /^Down 12 min, since .*\. HTTP 503\. We emailed you at /);
  assert.equal(status.href, "#/sites/shop");
});

test("the overview names every site that's down, and says when all is well", () => {
  const two = overviewStatus([site("Shop", "down"), site("Blog", "down"), site("Docs", "up")], [], NOW);
  assert.equal(two.head, "2 sites are down. Your other site is answering.");
  assert.equal(two.body, "Shop and Blog stopped answering.");
  const calm = overviewStatus([site("Docs", "up"), site("API", "up"), site("Old", "paused")], [], NOW);
  assert.equal(calm.head, "All 2 sites are answering.");
  assert.equal(calm.body, "");
  assert.equal(overviewStatus([site("Old", "paused")], [], NOW), null);
});

test("downtime adds up the overlap of each outage with the range", () => {
  const at = (d, h, m = 0) => new Date(2026, 11, d, h, m).toISOString();
  const incidents = [
    { website_id: "shop", website_name: "Shop", kind: "down", started_at: at(28, 23, 50), recovered_at: at(29, 0, 20) },
    { website_id: "shop", website_name: "Shop", kind: "down", started_at: at(29, 14, 1), recovered_at: null, resolved_at: null },
    { website_id: "blog", website_name: "Blog", kind: "down", started_at: at(29, 12, 52), recovered_at: at(29, 13, 1) },
    { website_id: "blog", website_name: "Blog", kind: "ssl", started_at: at(29, 9), recovered_at: at(29, 10) },
  ];
  // The range runs to 14:30, the end of its last bucket; it's 14:13 now.
  const sum = downtimeSummary(incidents, at(29, 0), at(29, 14, 30), "Days", NOW);
  // Shop: 20 min after midnight + 12 still going; Blog: 9. The certificate problem isn't downtime.
  assert.equal(sum.head, "Down 41 minutes in the last 24 hours.");
  assert.equal(sum.body, "Most of it was Shop: 32 minutes over 2 outages, and still going. Blog 9 minutes.");
  assert.equal(sum.href, "#/sites/shop");
  assert.equal(downtimeSummary([], at(29, 0), at(29, 14), "Days", NOW).head, "No downtime in the last 24 hours.");
  assert.equal(minutesWords(125), "2 h 5 min");
});

test("a card's graph breaks where checks failed, and says what it spans", () => {
  const series = [{ avg_ms: 100 }, { avg_ms: 140 }, { avg_ms: null }, { avg_ms: 120 }, { avg_ms: 110 }];
  const graph = sparkline(series);
  assert.equal(graph.low, 100);
  assert.equal(graph.high, 140);
  assert.equal((graph.line.match(/M/g) ?? []).length, 2);
  assert.equal(sparkline([{ avg_ms: null }]), null);
  assert.equal(recentWords([true, false, true]), "1 of the last 3 checks failed");
  assert.equal(recentWords([true, true]), "All of the last 2 checks passed");
  assert.equal(recentWords([]), "No checks yet");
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
      { name: "Old", status: "up", status_since: since, certificate: cert({ days_left: 3, check_enabled: false }) },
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

import {
  alertLine, formatDuration, incidentTimeline, parseRoute, preferencesBody, sortIncidents,
} from "../lib.js";

test("routes", () => {
  assert.deepEqual(parseRoute("#/sites/abc-1"), { page: "site", id: "abc-1" });
  assert.deepEqual(parseRoute("#/incidents"), { page: "incidents" });
  assert.deepEqual(parseRoute("#/alerts"), { page: "alerts" });
  assert.deepEqual(parseRoute(""), { page: "overview" });
  assert.deepEqual(parseRoute("#/sites/"), { page: "overview" });
  assert.deepEqual(parseRoute("#/nonsense"), { page: "overview" });
});

test("durations from seconds", () => {
  assert.equal(formatDuration(45), "45 s");
  assert.equal(formatDuration(25 * 60), "25 min");
  assert.equal(formatDuration(2 * 86400 + 4 * 3600), "2 d 4 h");
});

test("alert lines say what, where and whether it went", () => {
  const at = new Date(2026, 11, 29, 17, 6).toISOString();
  assert.match(alertLine({ channel: "email", kind: "down", status: "sent", sent_at: at }, NOW), /^Email: is down · sent 5:06/);
  assert.equal(
    alertLine({ channel: "slack", kind: "back_up", status: "failed", error: "HTTP 404" }, NOW),
    "Slack: is back up · not sent (HTTP 404)"
  );
  assert.equal(alertLine({ channel: "email", kind: "ssl_fixed", status: "pending" }, NOW), "Email: certificate is valid again · waiting to send");
});

test("an incident's timeline", () => {
  const at = (h, m) => new Date(2026, 11, 29, h, m).toISOString();
  const flapping = incidentTimeline(
    { kind: "down", state: "recovering", started_at: at(13, 31), last_failed_at: at(13, 46), recovered_at: at(13, 51), resolved_at: null, times_down: 2 },
    NOW
  );
  assert.deepEqual(flapping.map((s) => s.text), [
    "Stopped answering",
    "Failed again (down 2 times in all)",
    "Answering again",
    "Watching for 30 minutes before calling it resolved",
  ]);
  assert.equal(flapping[3].when, "now");
  const ssl = incidentTimeline({ kind: "ssl", state: "resolved", started_at: at(0, 1), recovered_at: at(9, 0), resolved_at: at(9, 0), times_down: 1 }, NOW);
  assert.deepEqual(ssl.map((s) => s.text), ["Certificate stopped being valid", "Certificate valid again", "Resolved"]);
});

test("ongoing incidents first, newest first within each group", () => {
  const i = (id, state, day) => ({ id, state, started_at: new Date(2026, 11, day).toISOString() });
  const sorted = sortIncidents([i(1, "resolved", 28), i(2, "open", 20), i(3, "resolved", 29), i(4, "recovering", 29)]);
  assert.deepEqual(sorted.map((x) => x.id), [2, 4, 3, 1]);
});

test("alert settings are checked before they're sent", () => {
  assert.deepEqual(
    preferencesBody({ email_enabled: true, email_threshold: "0", slack_enabled: false, slack_threshold: "15" }).body,
    { email: { enabled: true, threshold_minutes: 0 }, slack: { enabled: false, threshold_minutes: 15 } }
  );
  assert.match(preferencesBody({ email_threshold: "2.5", slack_threshold: "5" }).error, /^Email: /);
  assert.match(preferencesBody({ email_threshold: "5", slack_threshold: "" }).error, /^Slack: /);
  assert.match(preferencesBody({ email_threshold: "5", slack_threshold: "2000" }).error, /^Slack: /);
});

test("an incident ended by pausing says so, not that it recovered", () => {
  const at = (h, m) => new Date(2026, 11, 29, h, m).toISOString();
  const steps = incidentTimeline(
    { kind: "down", state: "resolved", ended_by: "checks_stopped", started_at: at(13, 1), last_failed_at: at(13, 11), recovered_at: null, resolved_at: at(13, 20), times_down: 1 },
    NOW
  );
  assert.deepEqual(steps.map((s) => s.text), ["Stopped answering", "Checks paused: ended without seeing it come back"]);
});

test("an explanation is shown in words, with what it relied on", () => {
  const done = explanationView({
    status: "done", likely_cause: "The server is returning errors.", what_happened: "It stopped answering.",
    check_first: ["The error log"], confidence: "medium", unsure_because: "One check is not much to go on",
    cited: [{ id: "E3", text: "Failed check: HTTP 503" }],
  }, true);
  assert.equal(done.sure, "Probably. One check is not much to go on");
  assert.equal(done.cited[0].id, "E3");
  assert.equal(done.action, "Explain again");

  assert.equal(explanationView(null, false), null); // explainer off: say nothing
  assert.equal(explanationView(null, true).action, "Explain this incident");
  assert.equal(explanationView({ status: "pending" }, true).action, null); // one at a time
  const failed = explanationView({ status: "failed", error: "The model declined to answer" }, false);
  assert.equal(failed.text, "No explanation this time: The model declined to answer.");
  assert.equal(failed.action, null);
});

test("resetTokenFrom reads only a well-formed reset link", () => {
  const token = "a".repeat(43);
  assert.equal(resetTokenFrom(`#reset=${token}`), token);
  assert.equal(resetTokenFrom(`#reset=${"b_-9".repeat(11)}`), "b_-9".repeat(11));
  assert.equal(resetTokenFrom("#reset=short"), null);
  assert.equal(resetTokenFrom(`#reset=${token}&x=1`), null);
  assert.equal(resetTokenFrom(`#/sites/1`), null);
  assert.equal(resetTokenFrom(""), null);
  assert.equal(resetTokenFrom(undefined), null);
});

const TOKEN_NOW = new Date("2027-01-01T12:00:00Z");
const token = (over = {}) => ({
  id: "1", name: "Laptop", prefix: "pc_ab12c", scope: "read", is_active: true,
  created_at: "2026-12-30T09:00:00Z", expires_at: "2027-03-31T12:00:00Z", last_used_at: null, ...over,
});

test("the tokens page has its own route", () => {
  assert.deepEqual(route("#/tokens"), { page: "tokens" });
});

test("a token in words: access, first characters, use and expiry", () => {
  const line = tokenLine(token(), TOKEN_NOW);
  assert.match(line, /^Read only · pc_ab12c… · made (\d+ Dec|Dec \d+) · never used · expires in 89 days$/);
  const used = tokenLine(token({ scope: "write", last_used_at: "2027-01-01T10:00:00Z" }), TOKEN_NOW);
  assert.match(used, /^Read and write · .* · last used 2 h ago · /);
  assert.match(tokenLine(token({ expires_at: "2026-12-31T00:00:00Z" }), TOKEN_NOW), / · expired$/);
  assert.match(tokenLine(token({ expires_at: null }), TOKEN_NOW), / · never expires$/);
});

test("revoked tokens aren't listed, and expired ones come after working ones", () => {
  const list = visibleTokens(
    [
      token({ id: "old", expires_at: "2026-12-31T00:00:00Z" }),
      token({ id: "gone", is_active: false }),
      token({ id: "ok" }),
    ],
    TOKEN_NOW,
  );
  assert.deepEqual(list.map((t) => t.id), ["ok", "old"]);
});

test("the Claude Code command carries the token and this PulseCheck's address", () => {
  const command = mcpCommand("pc_secret", "https://pulse.example");
  assert.match(command, /^claude mcp add pulsecheck --scope user \\\n/);
  assert.match(command, /--env PULSECHECK_TOKEN=pc_secret \\\n/);
  assert.match(command, /--env PULSECHECK_URL=https:\/\/pulse\.example \\\n/);
  assert.match(command, /uv run --directory \/path\/to\/pulsecheck-mcp pulsecheck-mcp$/);
});

test("list times are rough: minutes, hours, then days", () => {
  assert.equal(roughly(20_000), "just now");
  assert.equal(roughly(12 * 60_000), "12 min");
  assert.equal(roughly(118 * 60_000), "1 h");
  assert.equal(roughly(25 * 3600_000), "1 day");
  assert.equal(roughly((89 * 24 + 21) * 3600_000), "89 days");
});

const REFUSE_NOW = new Date("2027-01-01T12:00:00Z");
const siteWith = (over) => ({
  id: "s", name: "Reddit", url: "https://reddit.com", status: "up", status_since: "2027-01-01T00:00:00Z",
  last_error: null, certificate: { valid: true, days_left: 60, warning_days: 30 }, ...over,
});

test("a refusing site is for your information, not something that needs you", () => {
  const reddit = siteWith({ status: "refusing", last_error: "Refused the check with HTTP 403" });
  assert.deepEqual(needsYou([reddit], REFUSE_NOW), []);
  const [note] = forYourInformation([reddit, siteWith({ name: "Shop" })], REFUSE_NOW);
  assert.equal(note.title, "Reddit is refusing checks");
  assert.equal(note.detail, "It may be up, but it won't serve PulseCheck's checks.");
  assert.equal(note.pill, "12 h");
});

test("the overview counts a refusing site as not answering, and says why", () => {
  const sites = [siteWith({ name: "Shop" }), siteWith({ name: "Docs" }), siteWith({ status: "refusing" })];
  const status = overviewStatus(sites, [], REFUSE_NOW);
  assert.equal(status.head, "2 of 3 sites are answering.");
  assert.equal(status.body, "Reddit is refusing PulseCheck's checks: it may be up, but it won't say.");
  assert.equal(status.tone, "up");
});

test("for a refusing site, the recent checks are the ones before it refused", () => {
  assert.equal(recentWords([true, true], true), "All of the last 2 checks before it started refusing passed");
  assert.equal(recentWords([true, false], true), "1 of the last 2 checks before it started refusing failed");
  assert.equal(recentWords([], true), "No answered checks yet");
  assert.equal(recentWords([true, true]), "All of the last 2 checks passed");
});

test("a refusing site's page says what it means and what its owner can do", () => {
  const note = refusingNote({ name: "Docs", last_error: "Refused the check with HTTP 403: the site answered" });
  assert.match(note, /^Docs answers PulseCheck with HTTP 403, but won't serve it/);
  assert.match(note, /open no incidents, send no alerts and are left out of uptime/);
  assert.match(note, /User-Agent starts with PulseCheck\/\.$/);
  assert.match(refusingNote({ name: "X", last_error: null }), /^X answers PulseCheck, but/);
});

// --- each site against its own usual (#191) ---
const point = (hour, ratio, usual = 90) => ({
  start: new Date(Date.UTC(2026, 11, 29, hour)).toISOString(), ratio, usual_ms: usual, median_ms: ratio && Math.round(ratio * usual),
});
const speedSite = (name, state, extra = {}) => ({
  id: name.toLowerCase(), name, status: "up", series: [point(10, 1), point(11, 1)],
  speed: { state, peak_ratio: null, peak_at: null, since: null }, ...extra,
});

test("times are said in whole or one-decimal multiples, and a box reads as a sentence", () => {
  assert.equal(timesWords(3), "3×");
  assert.equal(timesWords(3.44), "3.4×");
  assert.equal(timesWords(12.6), "13×");
});

test("under the graph: a site slower than usual, still going, is named first", () => {
  const since = new Date(Date.UTC(2026, 11, 29, 11, 20)).toISOString();
  const docs = speedSite("Docs", "unusual", {
    series: [point(10, 1), point(11, 3.1, 95)],
    speed: { state: "unusual", peak_ratio: 3.4, peak_at: since, since },
  });
  const story = speedStory([speedSite("Shop", "usual"), docs], "Days");
  assert.equal(story.head, "Docs is slower than usual.");
  assert.equal(story.body,
    `Docs has taken 3.1× as long as usual to answer since ${clock(since)}. Usually about 95 ms at this hour.`);
  assert.equal(story.href, "#/sites/docs");
});

test("under the graph: an episode that is over says so", () => {
  const at = new Date(Date.UTC(2026, 11, 29, 6)).toISOString();
  const blog = speedSite("Blog", "unusual", { speed: { state: "unusual", peak_ratio: 2.5, peak_at: at, since: null } });
  const story = speedStory([blog], "Weeks");
  assert.equal(story.head, "Blog was slower than usual in the last 7 days.");
  assert.equal(story.body, `Blog took 2.5× as long as usual at ${clock(at)}, and is back to normal.`);
});

test("under the graph: calm, or still learning, never a guess", () => {
  assert.equal(speedStory([speedSite("Shop", "usual"), speedSite("New", "learning")], "Days").head,
    "Every site answered at its usual speed in the last 24 hours.");
  assert.equal(speedStory([speedSite("Shop", "usual"), speedSite("New", "learning")], "Days").body,
    "Still learning New's usual speed.");
  assert.equal(speedStory([speedSite("New", "learning")], "Days").head, "Still learning your sites' usual speed.");
  assert.equal(speedStory([speedSite("Old", "usual", { status: "paused" })], "Days"), null);
});

// --- certificates (#192) ---
const certSite = (name, days, renewal = { state: "learning" }, extra = {}) => ({
  id: name.toLowerCase(), name, url: `https://${name.toLowerCase()}.example`, status: "up", status_since: null, last_error: null,
  certificate: { valid: true, days_left: days, warning_days: 30, error: null, check_enabled: true,
    renewal: { usual_days_left: null, late_by_days: null, renewals: [], ...renewal } },
  ...extra,
});
const onTrack = { state: "on_track", usual_days_left: 30 };
const late = { state: "late", usual_days_left: 30, late_by_days: 6 };

test("a late renewal needs you, in words that say what to check", () => {
  const [item] = needsYou([certSite("Shop", 24, late)], NOW);
  assert.equal(item.title, "Shop certificate hasn't renewed");
  assert.equal(item.detail, "Usually renews with about 30 days left. Check its automatic renewal.");
  assert.equal(item.pill, "24 d left");
});

test("a certificate that renews itself on time doesn't need you, until the last week", () => {
  assert.deepEqual(needsYou([certSite("Blog", 28, onTrack)], NOW), []);
  assert.equal(needsYou([certSite("Blog", 6, onTrack)], NOW).length, 1);
  assert.equal(needsYou([certSite("New", 28)], NOW).length, 1); // still learning: the usual reminder
});

test("the runway lists certificates soonest first, amber only when it matters", () => {
  const sites = [
    certSite("Shop", 81, onTrack),
    certSite("Docs", 24, late),
    certSite("Blog", 28, onTrack),
    certSite("New", 12),
    certSite("Broken", null, {}, { certificate: { valid: false, error: "expired", check_enabled: true, days_left: null, warning_days: 30 } }),
    certSite("Plain", 50, onTrack, { url: "http://plain.example" }),
    certSite("Off", 5, onTrack, { certificate: { valid: true, days_left: 5, warning_days: 30, check_enabled: false } }),
  ];
  const rows = certificateRows(sites);
  assert.deepEqual(rows.map((r) => r.site.name), ["Broken", "New", "Docs", "Blog", "Shop"]);
  assert.deepEqual(rows.map((r) => r.tone), ["down", "warn", "warn", "calm", "calm"]);
  assert.equal(rows[2].note, "Usually renews with about 30 days left · 6 days late");
  assert.equal(rows[3].note, "Renews with about 30 days left");
  assert.equal(rows[1].note, "Still learning when it renews");
  assert.equal(rows[4].width, 81 / 90);
  assert.deepEqual(certificatesOff(sites), ["Off"]);
});

test("renewals read newest first, including one after expiry", () => {
  const at = (d) => new Date(Date.UTC(2026, 10, d, 12)).toISOString();
  const lines = renewalLines({ renewals: [
    { at: at(1), days_left: 30, issuer: "R3" },
    { at: at(20), days_left: -2, issuer: null },
  ] });
  assert.equal(lines.length, 2);
  assert.match(lines[0], /^Renewed .+, 2 days after it expired$/);
  assert.match(lines[1], /^Renewed .+ with 30 days left \(R3\)$/);
  assert.deepEqual(renewalLines(undefined), []);
});

// --- hovering over a graph (#195) ---
test("the pointer picks the nearest time slice, never past either end", () => {
  assert.equal(bucketAt(0, 48), 0);
  assert.equal(bucketAt(1, 48), 47);
  assert.equal(bucketAt(0.5, 48), 24);
  assert.equal(bucketAt(-0.2, 48), 0);
  assert.equal(bucketAt(1.3, 48), 47);
});

test("a slice's time range, with the day for the longer views", () => {
  const start = new Date(Date.UTC(2026, 11, 29, 14, 30)).toISOString();
  assert.equal(bucketWords(start, 1800, "Days"), `${clock(start)}–${clock(new Date(Date.UTC(2026, 11, 29, 15)))}`);
  assert.match(bucketWords(start, 3 * 3600, "Weeks"), /^\S+ \d+, .+–.+$|^\d+ \S+, .+–.+$/);
});

test("the overview box lists sites as the ribbons are stacked, top first, each with its colour (#216)", () => {
  const start = new Date(Date.UTC(2026, 11, 29, 14)).toISOString();
  const pt = (over) => ({ start, checks: 6, failed: 0, median_ms: 100, usual_ms: 100, ratio: 1, unusual: false, ...over });
  const sites = [
    { id: "s", name: "Shop", status: "up", series: [pt({})] },
    { id: "d", name: "Docs", status: "up", speed: { state: "unusual", peak_ratio: 3 },
      series: [pt({ median_ms: 285, usual_ms: 95, ratio: 3, unusual: true })] },
    { id: "n", name: "New", status: "up", series: [pt({ median_ms: 80, usual_ms: null, ratio: null })] },
    { id: "x", name: "Down", status: "down", series: [pt({ median_ms: null, ratio: null, failed: 6 })] },
    { id: "o", name: "Old", status: "paused", series: [pt({})] },
  ];
  const box = usualHover(sites, 0, [{ start, failed: 6 }], 1800, "Days");
  // Docs swells on top of the stack, New is calmest at the bottom; Down has no ribbon, so it comes last.
  assert.deepEqual(box.rows.map((r) => [r.name, r.text, r.tone]), [
    ["Docs", "285 ms · 3× usual (95 ms)", "warn"],
    ["Shop", "100 ms · usually 100 ms", "calm"],
    ["New", "80 ms · still learning its usual", "calm"],
    ["Down", "no answers", "down"],
  ]);
  // Each row carries its site's colour, the same one its ribbon is drawn in.
  const colors = siteColors(sites);
  box.rows.forEach((r) => assert.equal(r.color, colors.get(sites.find((s) => s.name === r.name).id)));
  assert.equal(box.note, "6 checks failed");
});

test("a site's box gives each part, the typical and slowest answer and checks, or says there were none (#203)", () => {
  const start = new Date(Date.UTC(2026, 11, 29, 14)).toISOString();
  const phases = { connect_ms: 18, tls_ms: 26, wait_ms: 70, download_ms: 6 };
  const box = siteHover({ start, checks: 6, failed: 1, avg_ms: 130, median_ms: 120, max_ms: 300, phases }, 1800, "Days");
  assert.deepEqual(box.rows.map((r) => [r.name, r.text]), [
    ["Downloading", "6 ms"], ["Waiting for the server", "70 ms"], ["Secure handshake", "26 ms"], ["Connecting", "18 ms"],
    ["Typical answer", "120 ms"], ["Slowest", "300 ms"], ["Checks", "6, 1 failed"],
  ]);
  // Older checks and pings aren't split: the box says so.
  const plain = siteHover({ start, checks: 6, failed: 0, median_ms: 120, max_ms: 300, phases: null }, 1800, "Days");
  assert.deepEqual(plain.rows.map((r) => r.name), ["Typical answer", "Slowest", "Checks"]);
  assert.match(plain.note, /Not split into parts/);
  assert.deepEqual(siteHover({ start, checks: 0, failed: 0, avg_ms: null, max_ms: null }, 1800, "Days").rows.map((r) => r.text),
    ["none in this time"]);
  assert.equal(hoverSentence({ title: "2 PM–2:30 PM", rows: [{ name: "Average", text: "120 ms" }], note: "1 check failed" }),
    "2 PM–2:30 PM. Average: 120 ms. 1 check failed.");
});

test("phases stack in the order they happen, with gaps where a slice isn't split (#203)", () => {
  const p = (connect, tls, wait, download) => ({ phases: { connect_ms: connect, tls_ms: tls, wait_ms: wait, download_ms: download }, median_ms: 1 });
  const series = [{ phases: null, median_ms: 90 }, p(10, 20, 100, 5), p(12, 22, 300, 6), { phases: null, median_ms: null }];
  const { bands, whole, height, measured } = phaseStack(series);
  assert.deepEqual(bands.map((b) => b.phase.key), ["connect_ms", "tls_ms", "wait_ms", "download_ms"]);
  assert.deepEqual(bands[2].lower, [null, 30, 34, null]); // waiting sits on connecting and the handshake
  assert.deepEqual(bands[3].upper, [null, 135, 340, null]);
  assert.deepEqual(whole, [90, null, null, null]); // answered, not split: one plain band
  assert.equal(height, 340);
  assert.equal(measured, 2);
  // Plain http: no handshake band at all.
  assert.deepEqual(phaseStack([p(10, null, 100, 5)]).bands.map((b) => b.phase.key), ["connect_ms", "wait_ms", "download_ms"]);
  assert.deepEqual(runs([null, 1, 2, null, 3]), [[1, 2], [4, 4]]);
});

test("certificates have their own page, and certificate items lead there (#201)", () => {
  assert.deepEqual(parseRoute("#/certificates"), { page: "certificates" });
  const [late] = needsYou([certSite("Shop", 24, { state: "late", usual_days_left: 30, late_by_days: 6 })], NOW);
  assert.equal(late.href, "#/certificates");
  const [soon] = needsYou([certSite("New", 12)], NOW);
  assert.equal(soon.href, "#/certificates");
  assert.equal(needsYou([{ ...certSite("Shop", 80), status: "down", status_since: NOW.toISOString() }], NOW)[0].href, undefined);
  assert.equal(certificatesWanted([certSite("Shop", 81, { state: "on_track", usual_days_left: 30 }),
    certSite("Docs", 24, { state: "late", usual_days_left: 30, late_by_days: 6 }), certSite("New", 12)]), 2);
});

// --- shades of up (#198) ---
// CIELAB ΔE (1976): how different two colours look. About 2 is just noticeable.
const lab = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047;
  const y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883;
  const f = (v) => (v > 0.008856 ? Math.cbrt(v) : 7.787 * v + 16 / 116);
  return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))];
};
const deltaE = (a, b) => Math.hypot(...lab(a).map((v, i) => v - lab(b)[i]));

test("each site's colour is a step on one turquoise gradient, readable, easy to tell apart, and never a warning (#211, #213)", () => {
  for (const color of SITE_COLORS) {
    assert.ok(contrastRatio(color, "#080908") >= 3.5, `${color} against the page and the avatar letter`);
    for (const name of ["warn", "down"]) assert.ok(deltaE(color, STATUS_COLORS[name]) >= 50, `${color} too close to ${name}`);
  }
  for (const [i, a] of SITE_COLORS.entries()) {
    for (const b of SITE_COLORS.slice(i + 1)) assert.ok(deltaE(a, b) >= 9.5, `${a} and ${b} look alike`);
  }
  // One gradient (#213): lightest to darkest, every step a visible one.
  const lightness = SITE_COLORS.map((c) => lab(c)[0]);
  lightness.slice(1).forEach((l, i) => assert.ok(lightness[i] - l >= 3, `${SITE_COLORS[i + 1]} isn't darker than the one before`));
  // The first greens failed: their closest pair was 6.7 apart.
  assert.ok(deltaE("#5ee0c8", "#2dd4bf") < 9.5);
  // Status colours are far apart from each other too, and readable as text.
  assert.ok(deltaE(STATUS_COLORS.warn, STATUS_COLORS.down) >= 25);
  for (const color of Object.values(STATUS_COLORS)) assert.ok(contrastRatio(color, "#14171a") >= 4.5, `${color} as text on a panel`);
  assert.equal(Math.round(contrastRatio("#ffffff", "#000000")), 21);
  assert.equal(Math.round(deltaE("#000000", "#ffffff")), 100);
});

test("each site keeps its colour, and a few sites never share one", () => {
  const sites = ["b1", "a2", "c3", "d4", "e5"].map((id) => ({ id }));
  const shades = siteColors(sites);
  assert.equal(new Set(shades.values()).size, 5);
  assert.deepEqual(siteColors([...sites].reverse()), shades); // order on the page doesn't matter
  // A site's colour doesn't depend on its status: a site that's down keeps it.
  assert.equal(siteColors(sites.map((s) => ({ ...s, status: "down" }))).get("a2"), shades.get("a2"));
  // Spread along the gradient: the first and last of a few sites get its two ends.
  assert.equal(shades.get("a2"), SITE_COLORS[0]);
  assert.equal(shades.get("e5"), SITE_COLORS.at(-1));
  assert.deepEqual([...siteColors(["a", "b", "c", "d"].map((id) => ({ id }))).values()], [0, 2, 3, 5].map((i) => SITE_COLORS[i]));
  // A paused site is grey and gives its step to the others.
  const paused = siteColors([...sites.slice(0, 4), { id: "e5", status: "paused" }]);
  assert.equal(paused.get("e5"), PAUSED_COLOR);
  assert.equal(paused.get("d4"), SITE_COLORS.at(-1));
  // More sites than shades: they wrap round, and every site still gets one.
  assert.equal(siteColors(Array.from({ length: 10 }, (_, i) => ({ id: `s${i}` }))).size, 10);
});

// --- the Certificates page (#206) ---
const dayMs = 86400000;
const from = (days) => new Date(+NOW + days * dayMs).toISOString();
const facts = (extra = {}) => ({
  issuer: "E5", issuer_org: "Let's Encrypt", key: "ECDSA P-256", tls_version: "TLSv1.3",
  names: ["shop.example", "www.shop.example"], lifetime_days: 90, next_renewal_at: null,
  renewals_this_year: 0, renewed_days_left: null, invalid_times: 0, invalid_seconds: 0, shorter_limit: null, ...extra,
});
// Certificates renewed every 60 days with 30 left, the current one with `days` left.
const history = (days, count = 3) => Array.from({ length: count }, (_, i) => {
  const back = (count - 1 - i) * 60;
  return { seen: from(days - 90 - back), expires: from(days - back), issuer: "E5" };
});
const docs = certSite("Docs", 12, { ...late, late_by_days: 18, certificates: history(12), details: facts({ renewals_this_year: 3, renewed_days_left: [29, 31] }) });
const blog = certSite("Blog", 64, { ...onTrack, certificates: history(64, 4),
  details: facts({ next_renewal_at: from(34), renewals_this_year: 4, renewed_days_left: [30, 30], invalid_times: 1, invalid_seconds: 3 * 3600, key: "RSA 2048", issuer: "R11" }) });
const api = certSite("API", 180, { state: "learning", certificates: [{ seen: from(-19), expires: from(180), issuer: "Sectigo" }],
  details: facts({ issuer: null, issuer_org: "Sectigo", lifetime_days: 199, key: "RSA 2048", tls_version: "TLSv1.2", names: ["api.example"],
    shorter_limit: { days: 100, since: "2027-03-15" } }) });

test("the Certificates page opens with what needs you, or that nothing does", () => {
  const one = certificateAnswer([docs, blog, api], NOW);
  assert.match(one.title, /^Docs hasn't renewed\. It expires on .+\.$/);
  assert.equal(one.detail, "The other two have time left. PulseCheck checks each certificate every day and learns when it usually renews.");
  assert.equal(one.tone, "warn");
  assert.equal(certificateAnswer([blog, api], NOW).title, "Every certificate has time left.");
  const broken = certSite("Shop", null, { state: "unknown" });
  broken.certificate.valid = false;
  const two = certificateAnswer([docs, broken, blog], NOW);
  assert.equal(two.title, "Two certificates need you: Shop and Docs.");
  assert.equal(two.tone, "down");
  assert.equal(certificateAnswer([], NOW), null);
});

test("four numbers open the Certificates page (#211)", () => {
  const stats = certificateStats([docs, blog, api], NOW);
  assert.deepEqual(stats.wanted, { value: "1", detail: "of 3 certificates", tone: "warn" });
  assert.equal(stats.next.value, "12 days");
  assert.match(stats.next.detail, /^Docs · /);
  assert.equal(stats.next.tone, "warn");
  assert.deepEqual([stats.renewals.value, stats.renewals.detail], ["7", "All before expiry"]);
  assert.deepEqual([stats.invalid.value, stats.invalid.detail, stats.invalid.tone], ["3 h", "One site, past year", "warn"]);
  // A renewal after expiry, and a certificate that isn't valid, say so.
  const lapsed = certSite("Old", 40, { ...onTrack, details: facts({ renewals_this_year: 2, renewed_days_left: [-3, 20] }) });
  const broken = certSite("Shop", null, { state: "unknown" });
  broken.certificate.valid = false;
  const worse = certificateStats([lapsed, broken], NOW);
  assert.equal(worse.wanted.tone, "down");
  assert.equal(worse.next.detail.startsWith("Old"), true); // an invalid one has no expiry to count down
  assert.deepEqual([worse.renewals.detail, worse.renewals.tone], ["One site renewed after expiry", "warn"]);
  assert.equal(certificateStats([], NOW), null);
});

test("each certificate's status is a few words and a tone, never colour alone", () => {
  const word = (site) => { const s = certificateStatus(certificateRows([site])[0]); return `${s.tone}: ${s.word}`; };
  assert.equal(word(docs), "warn: Renewal overdue");
  assert.equal(word(blog), "ok: Renews on time");
  assert.equal(word(api), "ok: Learning");
  assert.equal(word(certSite("Soon", 5, { state: "unknown" })), "warn: Expires soon");
  const broken = certSite("Shop", null, { state: "unknown" });
  broken.certificate.valid = false;
  assert.equal(word(broken), "down: Not valid");
  assert.equal(word(certSite("New", null, { state: "unknown" })), "calm: Not checked yet");
});

test("the timeline puts each site's certificates on one calendar", () => {
  const drawn = certificateTimeline([docs, blog, api], NOW);
  assert.deepEqual(drawn.rows.map((r) => r.site.name), ["Docs", "Blog", "API"]);
  assert.ok(drawn.today > 0 && drawn.today < 1);
  for (const row of drawn.rows) {
    // Earlier certificates end where the next one starts; only the last is current.
    row.bars.slice(1).forEach((bar, i) => assert.equal(bar.from, row.bars[i].to));
    assert.deepEqual(row.bars.map((b) => b.current), row.bars.map((_, i) => i === row.bars.length - 1));
  }
  const [d, b, a] = drawn.rows;
  assert.equal(d.tone, "warn");
  assert.equal(d.note, "12 days left · usually renews with 30 left");
  assert.match(b.note, /^64 days left · renews about .+$/);
  assert.equal(a.note, "180 days left · still learning when it renews");
  // The usual renewal point sits before the expiry; today has passed it for Docs.
  assert.ok(d.usualAt < drawn.today && b.usualAt > drawn.today);
  assert.equal(a.usualAt, null);
  // Months label the axis, with the year on January.
  assert.ok(drawn.months.some((m) => /^Jan 20\d\d$/.test(m.label)));
  assert.equal(certificateTimeline([certSite("New", 40)], NOW), null);
});

test("a heads-up only for certificates longer than the next limit", () => {
  const [item] = shorterCertificates([docs, blog, api]);
  assert.equal(item.site.name, "API");
  assert.match(item.text, /^API certificates last 199 days\. Certificates issued from .*2027 can last at most 100 days, so its next one will need renewing about twice as often\./);
});

test("each certificate's facts, in words, with what isn't known yet", () => {
  const [d, b, a] = certificateFacts([docs, blog, api]);
  assert.deepEqual([d.issuer, d.lasts, d.renewed, d.invalid, d.connection], [
    "Let's Encrypt (E5)", "90 days", "3 times this year, with 29–31 days left", "Never", "TLS 1.3 · ECDSA P-256",
  ]);
  assert.equal(b.renewed, "4 times this year, always with 30 days left");
  assert.match(b.invalid, /^Once, for 3 h/);
  assert.deepEqual([a.issuer, a.renewed, a.connection], ["Sectigo", "Not yet: one certificate so far", "TLS 1.2 · RSA 2048"]);
  const old = certSite("Old", 50, { state: "learning", certificates: history(50, 1),
    details: facts({ issuer: "R3", issuer_org: null, key: null, tls_version: null, names: [], lifetime_days: null }) });
  const [o] = certificateFacts([old]);
  assert.deepEqual([o.issuer, o.lasts, o.connection, o.names], ["R3", "Not known yet", "Not known yet", ""]);
  const many = certSite("Many", 50, { details: facts({ names: ["a.example", "b.example", "c.example", "d.example", "e.example"] }) });
  assert.equal(certificateFacts([many])[0].names, "a.example, b.example, c.example and 2 more");
  // A long intermediate name only repeats the organisation: the organisation alone.
  const sectigo = certSite("API", 50, { details: facts({ issuer_org: "Sectigo Limited", issuer: "Sectigo Public Server Authentication CA DV R36" }) });
  assert.equal(certificateFacts([sectigo])[0].issuer, "Sectigo Limited");
  // The table's other columns: when it expires, and its next renewal.
  const [row] = certificateFacts([docs], NOW);
  assert.equal(row.expires.left, "12 days left");
  assert.match(row.expires.date, /20\d\d/);
  assert.equal(row.next, "Overdue by 18 days");
  assert.match(certificateFacts([blog], NOW)[0].next, /^About /);
  assert.equal(tlsWords("TLSv1.2"), "TLS 1.2");
});

// --- the overview's ribbons (#208) ---
const slice = (median, usual, extra = {}) => ({ start: NOW.toISOString(), checks: 6, failed: 0, median_ms: median, usual_ms: usual,
  ratio: usual && median ? median / usual : null, unusual: false, ...extra });
const ribbonSite = (name, series, speed = { state: "usual" }, status = "up") => ({ id: name, name, status, series, speed });

test("a ribbon's thickness is the site's time against its usual", () => {
  assert.deepEqual(ribbonThickness(ribbonSite("A", [slice(100, 100), slice(200, 100), slice(50, 100)])), [1, 2, 0.5]);
  // Capped both ways, so one spike can't swallow the graph and a fast slice still shows.
  assert.deepEqual(ribbonThickness(ribbonSite("A", [slice(900, 100), slice(5, 100)])), [RIBBON_MAX, 0.2]);
  // No checks: nothing. Every check failed: a thin band, so the ribbon doesn't vanish.
  assert.deepEqual(ribbonThickness(ribbonSite("A", [slice(null, 100, { checks: 0 }), slice(null, 100, { failed: 6 })])), [0, 0.35]);
  // Still learning its usual: against its own median, so it shows from the first check.
  assert.deepEqual(ribbonThickness(ribbonSite("A", [slice(100, null), slice(200, null), slice(300, null)])), [0.5, 1, 1.5]);
});

test("ribbons touch, calmest at the bottom, so a slow site swells on top", () => {
  const docs = ribbonSite("Docs", [slice(100, 100), slice(300, 100, { unusual: true })], { state: "unusual", peak_ratio: 3 });
  const shop = ribbonSite("Shop", [slice(100, 100), slice(null, 100, { failed: 6 })]);
  const api = ribbonSite("API", [slice(150, 100), slice(100, 100)]);
  const old = ribbonSite("Old", [slice(100, 100), slice(100, 100)], { state: "learning" }, "paused");
  const { bands, height } = ribbonStack([docs, shop, old, api]);
  assert.deepEqual(bands.map((b) => b.site.name), ["API", "Shop", "Docs"]); // paused left out
  bands.slice(1).forEach((b, i) => assert.deepEqual(b.lower, bands[i].upper)); // no gaps
  assert.deepEqual(bands[0].lower, [0, 0]);
  assert.deepEqual(bands[2].upper, [1.5 + 1 + 1, 1 + 0.35 + 3]);
  assert.equal(height, 4.35);
  assert.deepEqual(bands[2].unusual, [false, true]);
  assert.deepEqual(ribbonStack([]).bands, []);
});

test("a check's result in words: its time, a refusal, or why it failed (#218)", () => {
  assert.equal(checkResult({ is_up: true, response_time: 120 }), "Answered in 120 ms");
  assert.equal(checkResult({ is_up: false, refused: true, status_code: 403 }), "Refused us (HTTP 403)");
  assert.equal(checkResult({ is_up: false, status_code: 503, error_message: "Answered with HTTP 503" }), "Answered with HTTP 503");
  assert.equal(checkResult({ is_up: false, status_code: 500, error_message: "Server error" }), "Server error (HTTP 500)");
  assert.equal(checkResult({ is_up: false, error_message: null }), "Failed");
});

test("the overview's snapshot: the slice's numbers, each site, the failed checks and what happened in it (#218)", () => {
  const start = "2026-12-29T16:30:00+00:00";
  const at = (m) => new Date(Date.UTC(2026, 11, 29, 16, 30 + m)).toISOString().replace("Z", ""); // m minutes into the slice
  const pt = (over) => ({ start, checks: 6, failed: 0, median_ms: 100, usual_ms: 100, ratio: 1, unusual: false, ...over });
  const sites = [
    { id: "s", name: "Shop", status: "up", series: [pt({})] },
    { id: "b", name: "Blog", status: "recovering", series: [pt({ failed: 3, median_ms: 300, usual_ms: 298 })] },
    { id: "o", name: "Old", status: "paused", series: [pt({ checks: 0 })] },
  ];
  const checks = [
    { website_id: "b", timestamp: at(1), is_up: false, refused: false, status_code: 503, error_message: "Answered with HTTP 503" },
    { website_id: "s", timestamp: at(2), is_up: true, response_time: 98 },
    { website_id: "s", timestamp: at(3), is_up: false, refused: true, status_code: 403 }, // a refusal isn't a failure
  ];
  const incidents = [{
    website_name: "Blog", kind: "down", started_at: at(1), last_error: "Answered with HTTP 503", recovered_at: at(31), times_down: 1,
    alerts: [{ channel: "email", kind: "down", status: "sent", sent_at: at(11) }, { channel: "email", kind: "down", status: "failed", sent_at: at(12) }],
  }];
  const snap = overviewSnapshot({ sites, i: 0, seconds: 1800, view: "Days", checks, incidents });

  assert.equal(+snap.to - +snap.from, 1800 * 1000);
  assert.deepEqual(snap.stats.map((s) => [s.label, s.value, s.tone]), [
    ["Checks", "12", ""], ["Failed", "3", "warn"], ["Sites answering", "2 of 2", ""],
  ]);
  // Sites as in the graph's box, paused ones left out, with how their checks went.
  assert.deepEqual(snap.sites.map((s) => [s.name, s.checks, s.checksTone, s.href]), [
    ["Blog", "3 of 6 failed", "warn", "#/sites/b"], ["Shop", "all 6 answered", "", "#/sites/s"],
  ].sort((a, b) => snap.sites.findIndex((s) => s.name === a[0]) - snap.sites.findIndex((s) => s.name === b[0])));
  assert.deepEqual(snap.failed.map((f) => [f.site, f.result]), [["Blog", "Answered with HTTP 503"]]);
  assert.equal(snap.failed[0].color, siteColors(sites).get("b"));
  // What happened inside the slice, oldest first: the recovery at 17:01 is in the next one, the failed alert isn't news.
  assert.deepEqual(snap.events.map((e) => e.title), ["Blog stopped answering", "Emailed you: Blog is down"]);
  assert.equal(snap.note, "");
  assert.match(overviewSnapshot({ sites, i: 0, seconds: 1800, view: "Days", checks, incidents, truncated: true }).note, /first/);
});

test("a site's snapshot lists every check with its result and where its time went (#218)", () => {
  const point = { start: "2026-12-29T16:30:00+00:00", checks: 2, failed: 1, median_ms: 120 };
  const snap = siteSnapshot({ point, seconds: 1800, view: "Days", checks: [
    { timestamp: "2026-12-29T16:31:00", is_up: false, refused: false, status_code: 503, error_message: "Answered with HTTP 503" },
    { timestamp: "2026-12-29T16:36:00", is_up: true, response_time: 120, connect_ms: 18, tls_ms: null, wait_ms: 96, download_ms: 6 },
  ] });
  assert.deepEqual(snap.stats.map((s) => [s.label, s.value, s.tone]), [
    ["Checks", "2", ""], ["Failed", "1", "warn"], ["Typical answer", "120 ms", ""],
  ]);
  assert.deepEqual(snap.checks.map((c) => [c.result, c.tone]), [["Answered with HTTP 503", "down"], ["Answered in 120 ms", ""]]);
  // Plain http has no handshake, so that part is left out rather than shown as zero.
  assert.deepEqual(snap.checks[1].parts, [
    { name: "Connecting", ms: 18 }, { name: "Waiting for the server", ms: 96 }, { name: "Downloading", ms: 6 },
  ]);
  assert.deepEqual(snap.checks[0].parts, []);
});

test("incident events can be kept to any window; Today still reads newest first (#218)", () => {
  const incidents = [{ website_name: "Shop", kind: "down", started_at: "2026-12-29T14:01:00", recovered_at: "2026-12-29T14:40:00", times_down: 1, alerts: [] }];
  const inside = incidentEvents(incidents, (at) => at < new Date("2026-12-29T14:30:00Z"));
  assert.deepEqual(inside.map((e) => e.title), ["Shop stopped answering"]);
});
