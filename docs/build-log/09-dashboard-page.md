# 09. The dashboard page (issue #139)

## In plain words

PulseCheck now has a face. Open it, sign in, and one screen tells you how your sites are doing.
At the top it says how many are up. A chart shows how fast they answer, with the same hours a
week earlier drawn faintly behind for comparison. Each site has a card with its status ("Down ·
12 min"), its uptime, and a row of dots, one per check, with failed checks in orange. On the right
is a short list of what needs you and what happened today. The page refreshes itself every minute.
There is also a demo that runs on recorded sample data, so anyone can see it without an account.

## Plan

- Design D from the mockups (dark frame, aqua accent), keeping only what makes sense for an
  uptime monitor.
- Plain HTML, CSS and JavaScript in `web/`, served by the API at `/`. No build step, no packages.
- Sign in and sign up; the access token in memory only; reloads sign in through the refresh cookie.
- The API needs, for the page: each site's latest checks (the dots), when its status began (the
  "12 min"), one series for all sites together (the chart), and an `until` to look at a past day
  and the week before.
- A recorded demo (`?demo`) for screenshots now and the public demo in M5.
- Tests: Python for the API and for serving the page; Node's built-in runner for the page logic.

## What was done

- **API additions** (`app/dashboard.py`, `GET /dashboard`):
  - `recent_checks`: each site's latest 48 checks, oldest first, read through the index;
  - `status_since`: when the current status began (an open incident's start, its recovery while
    settling, the last recovery or first check when up);
  - `summary.series`: all sites together, response times weighted by successful checks;
  - `until`: end the range at a past moment. Refused if in the future; a time with another zone is
    converted to UTC, not just stripped (a test fails if it isn't).
  - Every query in a range now stops at its end, so a past day doesn't count later checks.
- **Two form fixes found by building the page:** signing up demanded a Slack webhook and phone
  number (both optional settings), and adding a site demanded a `user_id` the server then
  replaced. Both are now optional.
- **The page** (`web/`): `index.html`, `styles.css`, `app.js` (drawing and events), `data.js`
  (live API or recorded files), `lib.js` (plain functions: durations, times, chart paths, what
  needs you, today's events). The chart is SVG drawn by hand: a smooth line that breaks at gaps
  instead of inventing values, the week before dashed, failed periods shaded.
- **Security:** the page gets a content security policy (only its own scripts, only its own API),
  `nosniff` and a strict referrer policy; the API docs keep FastAPI's own. Site names, addresses
  and errors are escaped before they go into HTML; a test feeds in an `<img onerror>` name.
- **Demo data:** `scripts/record_demo.py` plays 37 days of checks for five sample sites through
  the app's own incident and alert code, then saves what the API returns (`make demo-data`).
  The page reads it with `?demo` and shows a note that the data is a sample.

## Results

`make check`: lint clean, **197 Python tests passed** (was 184) and **13 web tests passed**.

Checked by hand:
- **Headless Chrome screenshots** of the demo at desktop and phone widths, in the Nairobi time zone.
- **End to end on a scratch copy** with its own Postgres 17 and no `.env`: migrated to head, served
  by uvicorn, driven through Chrome's debugging protocol. It signed up through the form, saw the
  empty state, added a site through the dialog ("First check soon"), and got the server's reason
  when adding it twice. After 6 hours of checks were seeded through the incident code, a reload
  signed back in by the refresh cookie and showed "Down · 15 min". No token was in browser
  storage, the content security policy blocked nothing, and signing out held after a reload.

## What was learned

- **Times without a zone are a trap.** The database stores UTC without saying so, and some answers
  pass that on. Browsers read such a time as local, so in Nairobi every incident would have been
  three hours off. The page now reads zone-less times as UTC, tested in three time zones.
- **Building the client finds the API's rough edges.** Neither form fix showed up in the API's
  own tests, because the tests sent every field.
- **A screenshot can lie about layout.** Headless Chrome won't make a window narrower than
  about 500 pixels, so a "phone" screenshot looked broken. Inside a real 390-pixel frame, it fit.
- **Old data must look old.** A paused site's last check showed "11:56 AM", which was really
  4 weeks earlier. Times from another day now carry their date, and paused sites show empty dots.

## Questions you could be asked

- **Why no React?** The page is one screen with a refresh every minute. Plain modules do that
  with nothing to install or upgrade, and the logic worth testing lives in plain functions.
- **Where is the token kept, and why?** In memory. `localStorage` survives and can be read by any
  injected script; the refresh cookie can't be read by scripts at all, so a reload uses it.
- **How do you stop a site name from running code?** Everything from the server is escaped before
  it goes into HTML, and the content security policy refuses inline scripts as a second line.
- **Why record demo data instead of faking it?** It's played through the real incident and alert
  code, so the demo shows what the product actually does, flapping and all.
