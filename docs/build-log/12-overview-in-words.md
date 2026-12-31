# 12. The overview, answered in words

Issue #147. Branch `issue-147-overview-refinement`.

## In plain words

The overview used to open with a chart and leave you to work out what it meant. Now its first
line answers the question you came with: "Shop is down. Your other 3 sites are answering." Under
the chart, two sentences say whether speed is normal and where the downtime went. A short list
on the right names the sites whose speed changed a lot since last week. Each site card shows a
small response-time graph in place of 48 dots, and paused sites drop to one slim line with a
"Resume checks" button. The row of day buttons and the big uptime number are gone: one said the
same thing as the Days, Weeks and Months buttons, the other repeated the chart's numbers.

## The plan

Agreed on the design canvas (design D) on 31 December 2026, one change at a time:

- A one-line answer at the top: what needs you now, or that nothing does.
- Under the chart, in words: is speed normal, and where did the downtime go (no second chart).
- "What changed": only real speed changes, biggest first.
- Site cards: a response-time graph for the range; failed checks as a count, in words.
- Paused sites as a line, out of the grid.
- Remove the day buttons and the uptime tile.
- Page only: everything comes from what the page already loads.

## What was done

- `web/lib.js` gained small pure functions, each with tests:
  - `overviewStatus` writes the top line. One site down: its name, how long, the error, and
    whether we emailed or posted to Slack. Several down: their names and a link to the incidents
    page. None down: how many sites answer, plus a note for any that are settling or waiting.
  - `speedSummary` compares the typical site (the middle of the sites' typical times) with the
    same hours a week earlier, or the period before.
  - `downtimeSummary` adds up, per site, how much of each down incident falls inside the range.
  - `speedChanges` lists sites whose typical speed moved at least 20% and at least 20 ms.
  - `sparkline` and `recentWords` draw the card graph and say "3 of the last 48 checks failed".
- `web/app.js` draws them; `web/index.html` and `web/styles.css` lose the day buttons, the dots
  and the uptime tile. On a phone the answer now comes first: it does the job the right-hand
  column used to be moved up for.
- `dayChips` and its test are gone with the day buttons. The demo recorder stops saving the 24
  past-day views only those buttons read: the demo data went from 286 KB to 123 KB, and the views
  it kept are unchanged apart from new random site ids.

## How it was checked

- `make check`: lint, the Python suite and the web tests (26, six of them new).
- The demo page, opened in headless Chrome at desktop and phone widths, read against the design.

## What was learned

- **Look at the real page, not only the tests.** The first screenshot said Shop had been down 12
  minutes at the top and 29 minutes in the downtime line. The dashboard's range ends at the close
  of its last time bucket (14:30), not at the moment of the recording (14:13), so an outage still
  going was counted 17 minutes into the future. Ongoing outages now stop at "now", and a test pins
  that exact case. The unit tests had passed because they used a range that ended at "now".
- **A sentence beats a small chart when there are only a few sites.** The design first had a
  stacked bar for "where the downtime went"; it made you match colours to a key to learn one name
  and one number.
- **A threshold needs two parts.** "20% slower" alone flags a 30 ms site that became 45 ms. Asking
  for 20% and 20 ms keeps the list to changes a person would care about.

## Questions you could be asked

- **Why compute the sentences in the browser and not in the API?** The page already loads every
  number they need. Adding an endpoint would mean a second copy of the same facts to keep in step.
  If a mobile app or an email digest needs the same sentences, that is the time to move them.
- **How is "down 32 minutes" worked out?** From the down incidents: the part of each one that
  falls inside the range, an ongoing one up to now. Certificate incidents are not downtime.
- **Isn't that approximate?** Slightly: an incident that bounces counts from its first failure to
  its last recovery. It matches what the incidents page shows, which matters more than a minute.
- **What if the incident list is cut short?** The page loads the newest 200 incidents. A month
  with more than 200 outages would be undercounted; at that point the API should sum downtime.
- **Why remove the day buttons?** The overview is about now. Looking at one past day is an
  investigation, which the incidents page and the coming reports page do better.
