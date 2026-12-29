# 00. Revamp plan

## In plain words

PulseCheck watches websites and should tell their owners when something goes wrong. Most of the
backend was built in 2025, but a review in December 2026 found that the checks don't work end to
end: uptime checks never run, every site would be recorded as down if they did, and certificate
results are saved wrongly. Alerts were never built. The plan is to fix the foundations first, then
add alerts, then a dashboard in the style of Grafana (our own, built for this one job), and finally
a small AI feature that explains an incident in plain words from the evidence collected.

## Where it stood (review of 28 December 2026)

- Built: login with refresh tokens, websites with search and paging, API keys, rate limiting, SSL
  and uptime check tasks on Celery, migrations.
- Tests: 4 of 36 passed. The `/api/v1` prefix broke their paths, the task tests wrote to the real
  Postgres, and the app needed Redis at a fixed address just to start.
- No CI, no `.env.example`.

## Bugs found

In the checks (each now has a strict expected-failure test, see entry 01):
1. The beat schedule names `app.tasks.uptime_checker.schedule_uptime_checks`; the module is
   `uptime_monitor`, so uptime checks are never scheduled.
2. HTTP checks request the bare host name (`example.com`), which httpx rejects, so every site is
   recorded as down.
3. On a non-200 answer `error_message` is never set, so the check crashes instead of recording "down".
4. SSL checks of saved websites always fail: `db.add(adhoc_ssl_log)` sits outside its `else`.
5. One-off SSL checks are never saved: `db.commit()` runs after the session has closed.
6. Failed one-off SSL checks build a log entry but never add it.

Found in review, tests to come in M1:
7. Refresh tokens: the check takes the first unexpired token of any user, so refresh works for one
   user at most.
8. The `/user/me` routes are never registered.
9. Redirects count as down, and response time is saved in seconds where the column says milliseconds.
10. SSL checks have no timeout, so one slow host can stall a worker; the one-off SSL endpoint is
    `async` but blocks the event loop.
11. Duplicate URLs are checked across all users, so one user's site blocks another's and reveals
    that it exists.
12. The server will connect to any address a user gives it, internal ones included (issue #85).
13. API key expiry is stored without a timezone (`sa.DateTime()`) and compared with a time that has
    one. Python refuses that comparison, so every generated key (all of them expire) likely gets a
    server error on the one-off SSL endpoint. To confirm with a test in M1.
14. `DB_PORT` is read but not used in the database URL.

## Milestones (one issue, branch and pull request each)

- **M0 An honest baseline:** tests that run anywhere, CI, `.env.example`, project docs.
- **M1 Fix the checks:** the bugs above, each with a test that fails first; timeouts; block
  internal addresses; Redis replaces RabbitMQ as the Celery broker (one fewer service to run).
- **M2 Incidents and alerts:** open an incident when a site goes down, close it when it comes back,
  respect thresholds; email and Slack first, SMS (paid) later.
- **M3 Dashboard:** in the style of Grafana: panels for status, uptime %, response time and days of
  certificate left, a time-range picker, an incident timeline, adding a site, alert settings. Plain
  HTML and JavaScript with charts drawn in SVG: no build step, no new dependencies. Calm words.
- **M4 Incident explainer:** when an incident opens, Claude reads only the evidence collected
  (status, error, timings, certificate, DNS) and says what happened, the likely cause and what to
  check first, citing the evidence and saying when it is unsure. One call per incident, not per
  check. Measured by a benchmark of recorded incidents with known causes.
- **M3 in three parts:** the dashboard API (M3a, #137), the overview page (M3b, #139), then
  per-site pages, the incidents page and alert settings (M3c).
- **M5 Demo:** recorded data replayed on a static host, a video, the README and the portfolio site.
- **M6 Data engineering** (added 29 December, issue #138): an Airflow schedule for hourly rollups,
  a nightly report and archiving old checks; dbt models with data-quality tests; DuckDB as the
  warehouse; backfills that can be rerun safely. Possibly Prometheus metrics (#106), and
  TimescaleDB weighed against plain rollups (#107). New dependencies are agreed when it's planned.

## Questions you could be asked

- **Why not start with the dashboard, the visible part?** A dashboard over broken checks shows
  confident nonsense. The data has to be right first.
- **Why build a Grafana-style dashboard instead of using Grafana?** Grafana is a general tool over
  any data; PulseCheck is one job (is my site up, is my certificate fine, what happened) done end to
  end, including alerts and explanations. Building the dashboard also shows the frontend work.
- **Where does AI help, and where doesn't it?** Not in the checks themselves: they are cheap and
  exact. It helps after an incident, turning raw evidence into a short explanation a person can act
  on, once per incident, and it is measured before it ships.
