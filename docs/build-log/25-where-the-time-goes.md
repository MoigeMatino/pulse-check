# 25. Where the time goes (#203)

## In plain words

PulseCheck could already say that a site was slower than usual, but not why. Now every check
times the four parts of asking a site for its page: finding and connecting to it, setting up the
secure (https) connection, waiting while the server works out its answer, and downloading the
answer. A site's page shows these as stacked bands, so if the "waiting" band swells, the server
is the cause; if "connecting" swells, it's the network. The owner suggested the idea from
cron-job.org's execution history graph, and chose to have this one graph replace the old
response-time line rather than sit beside it.

## The plan

1. Time each part of a check with httpx's built-in `trace` hook: no new dependency.
2. Store the four times on each check (a migration; older checks stay empty, not zero).
3. Give each chart slice the median of each part, in the dashboard's one call.
4. Draw them as stacked ribbons on a site's page, with hover; mock up where the graph goes and
   let the owner decide (design-options folder `2027-01-02-phase-ribbons`).
5. Test with a stand-in website on this machine; re-record the demo.

## What was done

- **Timing.** `PhaseTimer` is passed to each request as httpcore's `trace` extension. httpcore
  calls it as each step starts and completes (`connection.connect_tcp`, `connection.start_tls`,
  `http11.send_request_headers`, `http11.receive_response_headers`,
  `http11.receive_response_body`, ...). The steps map onto four phases; DNS happens inside
  `connect_tcp`, so connecting includes the address lookup. The hook sees every request of a
  redirect chain, so when a new request starts after an answer was read, it starts over: only
  the final request's phases are kept. A reused connection has 0 connecting; plain http has no
  handshake at all, stored as empty, not 0.
- **Storage.** `connect_ms`, `tls_ms`, `wait_ms` and `download_ms` on each check (migration
  `f8b3d1a6c2e9`), all nullable.
- **Dashboard.** Each point of a site's series gets `phases`: each part's median for the
  slice's good checks, or null. The same median code as the rest (Postgres
  `percentile_disc`, a Python median on SQLite), now given which column to measure.
- **The graph.** `phaseStack` stacks the phases bottom-up in the order they happen; slices
  with answers but no phases (older checks, pings) become one plain band so the Weeks and
  Months views aren't mostly empty after the deploy. Shades of the site's colour, a legend, the
  failed-check shading and the range buttons from the old chart. The hover gives each part, then
  the typical and slowest answer and the checks.
- **Failed checks, their own row.** The first version shaded any slice with a failed check in
  a full-height orange block behind the ribbons. The owner asked for a better way: one failure
  in six looked like an outage. Now a strip under the graph has a bar per slice, grey when every
  check answered, amber when some failed, orange when none did (design-options folder
  `2027-01-03-failed-checks`).
- **Demo.** Sample checks get phases (their own random generator, so the other sample numbers
  didn't change). On Docs, the demo site that slows down, the swell is all waiting.

## What was learned

- httpx already exposes everything needed: one `extensions={"trace": ...}` argument.
- Medians of parts don't add up to the median of the whole. Worth saying in the hover rather
  than pretending.
- Tests need the real thing for timing: `MockTransport` never calls the trace hook, so two
  tests use a real HTTP server on 127.0.0.1 that sleeps before answering, and check the sleep
  shows up as waiting. It's on this machine, so no test reaches a real website.

## Questions you could be asked

- **Why not time it yourself with `time.perf_counter()` around the request?** That gives only the
  total. The phases happen inside httpx; its `trace` hook is the supported way to see them.
- **Why only the final request after a redirect?** The check's verdict and its `response_time`
  are about the final answer; mixing in the redirect's phases would describe a different request.
- **Why can't you split DNS from connecting?** httpcore resolves the name inside `connect_tcp`.
  Separating it would mean resolving ourselves first, a second lookup. Not worth it for now;
  a thick connecting band already says "network or DNS".
- **Why do the parts not add up to the typical answer?** Each is the median of its own values,
  and a median of sums isn't the sum of medians. The hover says so.
- **Why replace the old chart rather than add one?** They had the same outline; two graphs of
  the same shape is one fact twice. The slowest answer is still in the hover and the 95% tile.
- **Why a strip for failures instead of shading the graph?** Shading was on or off, so one failed
  check looked like an outage, and it covered the speed it wasn't about. A strip keeps the two
  apart and says how bad it was in the colours the rest of the app uses: amber needs a look,
  orange is down.
- **What does it cost?** Four nullable integers per check, and four more median queries per
  dashboard load.
