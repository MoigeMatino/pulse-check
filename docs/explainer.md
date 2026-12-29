# How PulseCheck works, in plain words

## The job

You give PulseCheck a website. It keeps asking two questions on a schedule:
- **Is it up?** Every 5 minutes it requests the page (or pings the server) and records whether it
  answered, with what status, and how fast (in milliseconds). It follows redirects, and any final
  answer below 400 counts as up. If the site doesn't answer within 10 seconds, it tries again a
  little later, up to three times, before recording the site as down: one slow answer isn't an
  outage.
- **Is the certificate fine?** Once a day it opens a secure connection, reads the certificate, and
  records who issued it and how many days are left before it expires. A certificate the computer
  doesn't trust (expired, self-signed, for another name) is recorded as invalid, with the reason.

Everything it learns is stored, so you can look back: when did the site go down, for how long, is
it getting slower, when does the certificate need renewing.

## The parts

- **The API (FastAPI).** Where you sign up, log in, add websites and read their history. Every route
  is under `/api/v1`.
- **The database (Postgres).** Users, websites, and one row per check: `UptimeLog`, `SSLLog`, and
  `AdHocSSLLog` for one-off checks of sites that aren't saved.
- **The worker (Celery).** Runs the checks in the background, so the API stays fast. A scheduler
  (Celery beat) decides when; Redis carries the jobs from the scheduler to the workers (it is the "broker").
- **Redis.** Carries the background jobs, keeps their results, and counts requests for rate
  limiting on the public one-off SSL check.

## Keeping users apart

Everyone's websites live in the same tables, and each row says whose it is. Every request that
touches a website asks for "this website *of this user*", so someone else's website looks exactly
like one that doesn't exist (404). You can't add the same site twice, but two people can watch the
same site. A URL is stored in one spelling, so `https://Example.com/` and `https://example.com`
count as the same. A dedicated set of tests plays the wrong user on every route.

## Refusing private addresses

PulseCheck visits whatever address you give it, so it must not visit its own private network: its
database, or the cloud's metadata service that hands out passwords. Before saving a site, and again
before every check and every redirect, it looks up the host name and refuses it if it points
anywhere that isn't the public internet.

## Logging in

You log in with email and password and get two things: a short-lived **access token** (30 minutes)
that you send with each request, and a **refresh token** (7 days) kept in a cookie that only the
browser can see, used to get a new access token without logging in again. The database keeps only a
fingerprint (a SHA-256 hash) of each refresh token, so a leaked database can't be used to log in.
Logging out deletes it. Scripts use an **API key** instead.

## How we know it works

`make check` runs the formatters and linters, then the tests, in seconds, with no database server,
no Redis and no network: the tests use a temporary in-memory database and fake websites and
certificates. Tests marked "expected failure" each describe a known bug; when the bug is fixed the
test passes and the marker must come off. That keeps the list of what's broken honest.

## Words worth knowing

- **Uptime:** the share of checks in which the site answered correctly, e.g. 99.9% over 30 days.
- **TLS/SSL certificate:** the file that proves a site is who it says it is and lets the browser
  encrypt the connection. It expires; if nobody renews it, browsers show a scary warning.
- **Celery task:** a function that runs in the background on a worker, not inside the web request.
- **Rate limiting:** refusing a caller who makes too many requests too quickly (here, 60 a minute).
- **Redirect:** a site saying "this page is over there" (HTTP 301 or 302); browsers follow it.
- **Backoff with jitter:** waiting longer after each failed try, by a random amount, so retries
  don't all arrive at once.
- **Multitenancy:** many customers (tenants) sharing one system without seeing each other's data.
- **SSRF (server-side request forgery):** tricking a server into fetching something for you,
  usually inside its own network.
- **Expected failure (xfail):** a test we know fails today, kept on purpose to describe a bug.
