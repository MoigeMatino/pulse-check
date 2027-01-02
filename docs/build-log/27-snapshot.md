# 27. A snapshot of one moment (#218)

## In plain words

Pointing at a graph already told you that, say, "3 checks failed" in a half-hour. Now you can
click to see what those checks were. A panel slides in from the right: how many checks ran in
that half-hour, how each site did, each failed check with the reason it failed, and what
happened (a site going down, an email going out, a recovery). Buttons step to the half-hour
before or after. On one site's page, the panel lists every check in that half-hour and how its
time split up. The overview also gets the row of small bars under its graph that a site's page
has: grey when all checks answered, amber when some failed, orange when none did.

## The plan

- An endpoint for the checks in a time window, limited to the caller's sites, small enough that
  it can't be used to pull a whole history in one go.
- Two pure functions that turn a slice and its checks into what the drawer shows, one for the
  overview and one for a site, so the wording is tested without a browser.
- The drawer: opened from the graph or the strip, Earlier and Later, a line on the graph marking
  the slice, Escape or ✕ to close, focus going back where it came from.
- The demo records the last day's checks so the public demo can open snapshots.
- The owner chose a drawer from the right over an inline panel (mock-ups in
  `design-options/2027-01-03-snapshot`).

## What was done

- **`GET /checks?start=&end=&website_id=&failed=`** (`app/api/v1/routes/dashboard.py`): the
  checks in `[start, end)`, oldest first, with each check's answer and its four phases. At most
  12 hours (the widest slice: 30 days in 60) and 2000 rows, with `truncated` saying when there
  were more. Another user's site is a 404, the same as one that doesn't exist. A refusal isn't
  counted as a failure, as everywhere else. Seven tests in `tests/test_snapshot_checks.py`.
- **`overviewSnapshot` and `siteSnapshot`** (`web/lib.js`): the numbers, the rows, the failed
  checks and the events. The sites come in the hover's order with the hover's wording, so the box
  and the drawer agree. "What happened" reuses the "Today" list's wording: `todayEvents` became a
  filter over a new `incidentEvents(incidents, keep)`. `checkResult` says what a check did
  ("Answered in 120 ms", "Refused us (HTTP 403)", "Answered with HTTP 503").
- **The drawer** (`web/snapshot.js`, markup at the end of `index.html`): a request counter stops
  a slow answer from replacing a newer one when you step quickly. `setHover` gained a `pick`
  option: a mouse click picks; on touch the first tap shows the box and a second tap on the same
  slice opens it; Enter picks the focused slice. The box ends with "Click for a snapshot of this
  time" ("Tap again" on touch screens).
- **The checks strip on the overview**: `drawCheckStrip` moved out of `drawPhases` so both graphs
  share it, and its bars now open the drawer. The bars are narrower, so the last two slices no
  longer overlap where the end bar is held inside the frame.
- **Room for the drawer**: at 1100 px and wider, the layout pads its right side and the
  overview's side column steps aside while the drawer is open. Below that the drawer covers the
  page, and on a phone it stops above the tab bar.
- **Demo**: `scripts/record_demo.py` writes `web/demo/checks.json` (the last day, about 260 KB),
  and the video opens Blog's amber bar, steps Later to Shop going down, and closes.

## What was learned

- The first build put the drawer over the page, and it covered the graph's right edge, which is
  where the newest slice is and so what people click most. Making room for the drawer fixed
  that; the mock-up hadn't shown it because its slice sat further left.
- Centring bars on the graph's points and holding the end bars inside the frame makes the last
  two overlap unless the bars are narrower than two-thirds of the spacing. It looked like one
  amber bar when there were two.
- The demo's site ids are random on every recording, so links to a demo site's page change with
  each `make demo-data`. Nothing depends on them, but a screenshot script that hard-codes one
  breaks.

## Questions you could be asked

- **Why a new endpoint rather than the existing uptime-logs one?** That one is per site and pages
  through failures with a cursor. A snapshot wants every site's checks in one window in one
  request, and a hard limit on the window so it can't pull a history.
- **How do you stop someone reading another user's checks?** The query only ever includes the
  caller's site ids; asking for another user's site by id gets the same 404 as a site that
  doesn't exist, so it doesn't reveal that the site exists. There's a test for both.
- **Why 12 hours and 2000 rows?** 12 hours is the widest slice the graphs draw (30 days in 60).  A
  check every five minutes is 144 per site in 12 hours, so the cap is reached at about 14 sites
  in the Months view; the answer says `truncated` and the drawer says it's showing the first ones.
- **Why can't the drawer cover the page?** It hid the slice it was describing. On a wide screen it
  takes the side column's place instead.
- **Why two taps on a phone?** One tap shows the box, as before, so reading a value doesn't throw
  a drawer over the page; a second tap on the same slice means you want more.
