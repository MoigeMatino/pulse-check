# 02. Make the checks work (issue #122)

## In plain words

PulseCheck's two checks, "is the site up?" and "is the certificate fine?", didn't work end to end.
The uptime check was never scheduled. When it did run, it recorded every site as down. Certificate
results were saved wrongly or not at all. This change fixes all of that. It also teaches the uptime
check a few things a real monitor needs: follow redirects, wait for a slow answer more than once
before saying a site is down, and never wait forever.

## Plan

Start from the six tests that described the bugs (entry 01), make each pass, remove its
expected-failure marker, and add tests for what review found: redirects, milliseconds, timeouts and
ping.

## What was done

**Scheduling**
- The beat schedule now names `app.tasks.uptime_monitor.schedule_uptime_checks`.
- The worker's `include` lists the task modules. Listing the package `app.tasks` registered
  nothing, so a worker would have refused the task even with the right name.
- A test starts a fresh Python process and loads tasks the way a worker does. The test's own
  imports can't hide a missing task.

**Uptime**
- HTTP checks request the full URL. Before, they sent the bare host name, which httpx rejects.
- Redirects are followed, and an answer below 400 means up (decision 005).
- A non-200 answer is recorded as down with its status: "Answered with HTTP 503".
- Response time is stored in milliseconds, as the column says. Before, it was in seconds, so a
  0.2-second answer rounded to 0.
- A timeout is retried with backoff and jitter, and recorded as down only on the last try.
- Connection errors, DNS failures and invalid URLs are recorded as down with the reason.
- Ping: no answer means down. A server that can't send pings records nothing.

**SSL**
- One path saves every result: `SSLLog` for saved websites, `AdHocSSLLog` for one-off checks, on
  success and on failure, committed inside the session.
- A successful check also updates the website's `ssl_expiry_date` and `ssl_last_checked`, which the
  dashboard will need.
- A 10-second timeout on the connection and handshake.
- Expiry is read in UTC (decision 006). A certificate the system doesn't trust is recorded as
  invalid, with the reason.
- The one-off SSL endpoint is a plain `def`, so FastAPI runs it in a thread. As `async def` it
  blocked every other request while it waited on the network.

## Results

`make check`: **57 passed**, no expected failures left (was 36 passed, 6 xfailed). Run against the
old code, 19 of the 24 task tests fail; the 5 that pass cover behaviour that was already right.

## What was learned

- Two bugs can hide one another. The wrong task name hid the empty `include`. A test that imports
  the tasks itself would have passed with the name fixed and the worker still broken.
- "Down" is a product decision, not only a technical one: redirects and one slow answer would
  otherwise page someone at 3am for a healthy site.

## Questions you could be asked

- **Why retry a timeout instead of recording it at once?** One slow answer isn't an outage. Confirming
  before recording "down" keeps false alarms out of the history and, later, out of the alerts.
- **Why is a redirect "up"?** Most healthy sites redirect. What matters is whether the place you end
  up answers.
- **How do you test a timeout without waiting?** The fake website raises httpx's timeout error at
  once, and the test sets Celery's retry count to the last attempt to check what happens then.
- **Why a subprocess in a unit test?** It is the only way to see the worker's view: a fresh
  interpreter that knows only what `include` loads.
