# 10. Site pages, incidents and alert settings (issue #141)

## In plain words

The overview says how all your sites are doing; these pages let you look closer and act. Click a
site to see its own chart, its failed checks with their errors and its incidents, and to rename it,
pause it or delete it. The incidents page lists every outage as a short story: when it started,
whether it bounced, when it came back, and which alerts went out. The alerts page is where you
choose email and Slack, how long to wait before being told, and the Slack address to post to.

## Plan

- Pages at `#/sites/<id>`, `#/incidents` and `#/alerts`: hash routes, so no server changes and the
  recorded demo still works from static files. The sidebar icons become real links.
- Use the API as it is: the dashboard (per-site series are already in it), incidents with their
  alerts, failed checks from the logs route, website edit and delete, preferences, and the Slack
  webhook on the profile.
- Demo: record failed checks and preferences too; changes are off in the demo.
- New pure logic in `web/lib.js`, tested with Node.

## What was done

- **Site page:** status and since when, uptime, typical and slow (95%) answers, checks, the
  certificate; the chart (average solid, slowest dashed, failed periods shaded) for a day, week
  or month; the failed checks in that range, newest first; the site's incidents. Rename (dialog),
  pause or resume, certificate checks off or on, delete (a dialog that says the history goes with
  it, and suggests pausing instead). An address for a deleted site says so plainly.
- **Incidents page:** ongoing first, then all, newest first. Each shows its timeline (stopped,
  failed again, answering again, watching for 30 minutes, resolved) and each alert with its
  channel and whether it was sent, waiting, or failed and why.
- **Alert settings:** email and Slack on or off, the wait in minutes (checked before sending: a
  whole number from 0 to 1440), the Slack webhook (set, replace or remove; the API never sends it
  back, only whether one is set). A refresh never redraws the form, so it can't wipe your typing.
- **Two backend fixes found by the page:**
  - A site with no failed checks got **404 "SSL logs not found"** from the uptime logs route; the
    SSL logs route had the same pattern. Both TODOs said to return an empty list; they now do,
    with a test that failed first. A missing website is still 404.
  - The dashboard now says whether a site's **certificate checks are on**. With them off, "needs
    you" and the attention count no longer warn from a stale expiry date.
- **Shared code:** `web/ui.js` (avatars, the chart) is used by the overview and the site page;
  `web/pages.js` holds the three new pages.

## Results

`make check`: lint clean, **198 Python tests passed** (was 197) and **19 web tests passed** (was 13).

End to end on a scratch copy (own Postgres 17, no `.env`), driven through Chrome's debugging
protocol: opened a site from its card, renamed it to `Renamed <b>site</b>` (shown as text, not
HTML), paused and resumed it, switched certificate checks off and on, looked at the week, saw its
incident on the incidents page, was refused a 2.5-minute wait and a non-Slack webhook (with the
server's reason), saved a real-looking webhook, removed it, deleted the site and followed its old
address. Screenshots of every page from the demo, desktop and phone.

## What was learned

- **Using your own API from a page finds what its tests don't.** The 404 for "no failed checks"
  had a TODO for months; the first page that asked for failed checks hit it immediately.
- **Stale data needs a rule, not just a label.** Turning certificate checks off left an expiry
  date that would have kept raising alarms; the fix had to be in both the API and the page.
- **A form and an auto-refresh fight.** Redrawing everything every minute is fine for numbers and
  wrong for a form someone is typing in.

## Questions you could be asked

- **Why hash routes instead of real paths?** They need nothing from the server and work in the
  static demo. Real paths would need the server to answer every path with the page.
- **Why does delete suggest pausing?** Deleting removes the history too (decision 014). Pausing
  keeps it; most people who want quiet want that.
- **Why doesn't the page show the Slack webhook you saved?** It's a secret: anyone holding it can
  post to your channel. The API only says whether one is set.
