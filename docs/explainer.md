# How PulseCheck works, in plain words

## The job

You give PulseCheck a website. It keeps asking two questions on a schedule:
- **Is it up?** Every 5 minutes it requests the page (or pings the server) and records whether it
  answered, with what status, and how fast.
- **Is the certificate fine?** Once a day it opens a secure connection, reads the certificate, and
  records who issued it and how many days are left before it expires.

Everything it learns is stored, so you can look back: when did the site go down, for how long, is
it getting slower, when does the certificate need renewing.

## The parts

- **The API (FastAPI).** Where you sign up, log in, add websites and read their history. Every route
  is under `/api/v1`.
- **The database (Postgres).** Users, websites, and one row per check: `UptimeLog`, `SSLLog`, and
  `AdHocSSLLog` for one-off checks of sites that aren't saved.
- **The worker (Celery).** Runs the checks in the background, so the API stays fast. A scheduler
  (Celery beat) decides when; a message broker (RabbitMQ today, Redis after M1) carries the jobs.
- **Redis.** Counts requests for rate limiting on the public one-off SSL check.

## Logging in

You log in with email and password and get two things: a short-lived **access token** (30 minutes)
that you send with each request, and a **refresh token** (7 days) kept in a cookie that only the
browser can see, used to get a new access token without logging in again. Scripts use an **API key**
instead.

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
- **Expected failure (xfail):** a test we know fails today, kept on purpose to describe a bug.
