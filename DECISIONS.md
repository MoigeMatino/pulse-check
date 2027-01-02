# Decisions

The choices that shape PulseCheck, newest last. Each says what was decided, why, and what it costs.

## 001. Revamp: fix the backend before building the dashboard (28 December 2026)

**Decision.** Fix the known backend bugs first, then add incidents and alerts, then the dashboard,
then an AI incident explainer.
**Why.** A dashboard over checks that never run, or that record every site as down, would show
confident nonsense. The data has to be right before anything draws it.
**Cost.** Nothing visible to show for the first milestones.

## 002. Known bugs are strict expected failures (28 December 2026)

**Decision.** Each known bug gets a test that describes the correct behaviour, marked
`xfail(strict=True)` with the bug written in the reason.
**Why.** CI stays green while the bugs stay visible, and strict mode fails the run the moment a bug
is fixed, so the marker has to come off. The list of known bugs cannot quietly go stale.
**Cost.** An xfail passes for any failure, not only the one named, so each one was checked by
running with `--runxfail` to see that it fails for the stated reason.

## 003. Tests run on SQLite, with no Docker (28 December 2026)

**Decision.** Tests use an in-memory SQLite database, the Celery tasks are pointed at it, the
network is replaced, and rate limiting is switched off when `REDIS_URL` is unset.
**Why.** Anyone can run the suite in seconds, on any machine and in CI, with nothing to start first.
**Cost.** SQLite is not Postgres: enum and timezone behaviour can differ. A Postgres job in CI can be
added later if a bug slips through this gap.

## 004. The tasks convert ids at the boundary (28 December 2026)

**Decision.** The Celery tasks turn the website and API key ids they receive into `UUID`s first.
**Why.** Celery sends arguments as JSON, so ids arrive as strings. Postgres accepts strings, SQLite
does not, and the tests could not tell real bugs from this difference.
**Cost.** None.

## 005. What "up" means (29 December 2026)

**Decision.** An HTTP check follows redirects; the site is up if the final answer is below 400. A
timeout is retried up to three times, with backoff, before the site is recorded as down. If the
server itself can't send pings (no permission), nothing is recorded.
**Why.** Most sites redirect (http to https, / to /home or a login page); counting that as down
would raise false alarms on healthy sites. One slow answer isn't an outage, and an alert that cries
wolf gets muted. A ping that this server can't send says nothing about the website.
**Cost.** A site that only answers with a redirect to an error page counts as up, and a real outage
is recorded a few minutes later than the first timeout.

## 006. Certificate times are stored in UTC (29 December 2026)

**Decision.** The SSL check reads the expiry with `not_valid_after_utc` and compares it with the
current time in UTC.
**Why.** The old code compared a local time with the certificate's time, and `not_valid_after` is
deprecated in `cryptography`. Days left came out wrong by the server's offset from UTC.
**Cost.** None.

## 007. Refresh tokens are stored as SHA-256 hashes (29 December 2026)

**Decision.** A refresh token is 32 random bytes (`secrets.token_urlsafe`). The database stores its
SHA-256 hash and finds it by that hash, through the index that already existed.
**Why.** bcrypt is right for passwords, which people choose and which must be slow to guess. But it
is salted, so the same token hashes differently every time, and the only way to find a token was to
check them one by one. The old code checked only the first, so refresh worked for one user at most.
A random 32-byte token can't be guessed, so a fast, unsalted hash is safe and can be looked up.
**Cost.** Refresh tokens issued before this change no longer match: those users log in again, once.
No migration is needed (the column and index stay).

## 008. Multitenancy: one shared database, every row owned (29 December 2026)

**Decision.** Each user is a tenant. All users share one database and one set of tables, and every
website carries its owner's `user_id` (the "pool" model). Every website lookup takes the user. A
website you don't own answers 404, exactly like one that doesn't exist. URLs are unique per user,
enforced by the database (`uq_website_user_url`). `tests/test_isolation.py` tries every website
route as another user, and fails if a new route isn't on its list.
**Why.** The pool model is the cheapest to run and the usual start for software like this. A schema
or database per tenant ("silo") is for customers who need physical separation, which nobody here
does. 404 rather than 403, because 403 would confirm the website exists.
**Not now: Postgres row-level security,** where the database itself filters rows by tenant. It is
real defence in depth, but the workers must read across all tenants and the tests run on SQLite,
so it costs more than it protects at this size. It is the next step if PulseCheck gets teams or
paying customers; then the tenant becomes the team, and the same pattern applies.
**Cost.** Isolation rests on the application code and on the test suite staying complete.

## 009. Checks refuse private addresses (29 December 2026)

**Decision.** Before saving a website, before every check, and before every redirect a check
follows, the host name is resolved. If any of its addresses is private, loopback, link-local,
reserved or multicast, it is refused. The SSL check connects to the address it vetted.
**Why.** Otherwise a user could point PulseCheck at our own network (the database, Redis, or a cloud
metadata service that hands out credentials). This is server-side request forgery (SSRF). Checking
at save time gives a clear error; checking at each run catches DNS that changed since.
**Cost.** Sites on a private network can't be monitored (issue #85 asks about that; a self-hosted
mode could allow it later). One gap is left on purpose: the HTTP check resolves the name to vet it,
then httpx resolves it again to connect, so a server that answers DNS differently twice in a row
(DNS rebinding) could slip through. The risk is limited because an uptime check returns only a
status code and a time, never the page. Closing it means a custom httpx transport that connects to
the vetted address; worth doing before any feature that returns page content.

## 010. Migrations never delete user data (29 December 2026)

**Decision.** The migration that makes URLs unique stops and lists the duplicates if a user has the
same site twice in different spellings, instead of choosing one to delete.
**Why.** Which copy to keep, with its history, is the owner's call, not a migration's.
**Cost.** Someone has to fix the data by hand before upgrading, if this ever happens.

## 011. Redis is the only queue; RabbitMQ is gone (29 December 2026)

**Decision.** Celery uses Redis as its broker and result backend, on separate database numbers (0
rate limiting, 1 queue, 2 results). RabbitMQ is removed from Compose.
**Why.** Redis was already there for rate limiting. One service fewer to run, configure, secure and
pay for when hosted. At PulseCheck's volume (a check per site every 5 minutes), RabbitMQ's
strengths (complex routing, stronger delivery guarantees) aren't needed.
**Cost.** With Redis, a task a worker took but never finished (the worker was killed) is only
redelivered after the visibility timeout (an hour by default). For a check that runs again in 5
minutes anyway, that's fine.

## 012. Pin Postgres 17 in Compose (29 December 2026)

**Decision.** `image: postgres:17`, not `image: postgres`.
**Why.** The unpinned image became Postgres 18, which refuses to start with data mounted at
`/var/lib/postgresql/data`, so the stack no longer started on a fresh machine. 17 was current when
the existing volumes were created, so it keeps them usable.
**Cost.** Moving to 18 later needs a planned upgrade (`pg_upgrade`, new mount point).

## 013. Alerts follow incidents, with a 30-minute flapping window (29 December 2026)

**Decision.** Checks feed incidents: periods when something was wrong, from first failure to
confirmed recovery. An incident opens on the first failed check and is "recovering" from the first
good one. It counts as resolved only once the site has stayed up for the flapping window, 30
minutes. If the site goes down again inside the window, the same incident reopens and counts the
bounce (`times_down`). Certificate incidents have no window: the check is daily, so the first valid
certificate resolves them.
**Why.** Alerting on each failed check sends a message every 5 minutes; alerting on each up/down
change floods you when a site flaps (an overloaded server, a half-broken deploy). Both teach people
to mute alerts. One incident per problem means, in M2b, one "down" message and one "back up".
**Cost.** The "back up" message waits until the site has stayed up for 30 minutes. A longer window
means fewer messages but later news of the final recovery; 30 minutes is a common middle ground,
and it's one constant (`FLAPPING_WINDOW`).

## 014. Deleting a website deletes its history (29 December 2026)

**Decision.** Uptime logs, SSL logs and incidents are deleted with their website (`ON DELETE
CASCADE`). Tests enforce foreign keys on SQLite, as Postgres always does.
**Why.** Postgres refused to delete any website that had been checked, so deleting worked only in
the tests, where SQLite ignored foreign keys. History without its website can't be shown or used.
**Cost.** Deleting is final. Pausing a website (`is_active`) keeps its history.

## 015. When alerts go out, and never twice (29 December 2026)

**Decision.**
- A downtime incident alerts once it has lasted the user's threshold (5 minutes by default).
- "Back up" goes out when the incident is resolved, and only if "down" went out.
- An invalid certificate alerts at once; "valid again" follows only if that alert went out.
- Expiry reminders go at the website's warning threshold (30 days), 7 days and 1 day. Only the
  nearest mark reached is sent, once per certificate.
- Every message has a `dedupe_key`, unique in the database.
- Email is on by default. Slack is on once the user sets a webhook, which must be on
  `hooks.slack.com`.

**Why.**
- One failed check is often a blip, so it shouldn't wake anyone.
- One problem gets one "down" and one "back up", however much it flaps.
- The unique key turns "never send twice" from a hope into a database rule that retries, a
  flapping site or overlapping checks can't break.
- Slack's host is fixed so the server can't be made to post anywhere else.

**Cost.**
- A 5-minute outage is reported up to 5 minutes late.
- Alerts are decided when a check runs, every 5 minutes, so a threshold takes effect at the first
  check after it: 1 to 5 minutes all alert on the second failed check. Someone who wants every blip
  sets 0, which alerts on the first.

## 016. Save alerts with the check; send after; sweep what was missed (29 December 2026)

**Decision.**
- A check saves its log, its incident and any notification in one transaction.
- The notification is handed to the queue only after the commit.
- The scheduler re-queues any notification still unqueued after 5 minutes.
- Sending retries with backoff. A missing setup (no SMTP, no webhook) fails at once, with the
  reason saved.

**Why.**
- Sending inside the transaction could email about a check that then failed to save.
- Sending after it could lose the alert if the process dies in between. The sweep closes that gap:
  the database is the record of what must be sent (the "outbox" pattern).
- The end-to-end run hit exactly this. A crash between commit and queue left an alert pending, and
  the sweep sent it.

**Cost.**
- A notification that waits in a busy queue for more than 5 minutes can be queued twice. The send
  task skips anything already sent, so a double send needs two workers at the same moment.

## 017. Test sessions behave like production's (29 December 2026)

**Decision.** The test database session expires objects on commit, as production's does.
**Why.** The tests had `expire_on_commit=False`, which kept objects readable after their session
closed. So a bug that crashed every alert in production passed every test. The first
end-to-end run found it. It's the second time a forgiving test setup hid a bug; the first was
SQLite ignoring foreign keys (014).
Likewise, a test that queues a background task now fails unless it replaces that task. One test had
been queueing to a real Redis server on the developer's machine; CI, with no Redis, caught it.
**Cost.** None found: every test passed unchanged once the bug was fixed.

## 018. The database does the dashboard's counting (29 December 2026)

**Decision.** `GET /dashboard` asks the database for one row per site per chart bucket (checks,
failures, average and slowest response) and, on Postgres, for the percentiles. Python only
arranges the results. Where Postgres and SQLite differ (bucket arithmetic, and percentiles, which
SQLite lacks), the difference is kept in one function each. The Postgres side was checked against
a plain-Python version on generated data, with identical results (a one-off run, not in CI).
**Why.** The first version fetched every check and counted in Python. Timed on Postgres with 10
sites and 30 days of checks (86,400 rows):
- 30 days took 9 seconds;
- reading only the needed columns brought that to 4;
- counting in the database, 1.2;
- percentiles in the database, 0.43, with identical results at every step.

A profile showed where the time went: turning 86,000 rows into Python objects, mostly parsing each
row's website id.
**Cost.** Two code paths, of which the tests run only the SQLite one. The Postgres one was checked once
by hand; a CI job with a Postgres service would keep checking it. At about 100 sites, or a 90-day range, the next step is a table of hourly totals
kept up to date by the checks, so the dashboard never reads single checks.

## 019. The dashboard is plain files served by the API, signed in with a token in memory (29 December 2026)

**Decision.** The page is HTML, CSS and ES modules in `web/`, served at `/` by the API itself
(Starlette's `StaticFiles`, already installed), with no build step and no packages. The access
token lives in a JavaScript variable only. A reload signs in again through the refresh cookie,
which scripts can't read. The page has a content security policy that runs only its own scripts;
everything from the server is escaped before it goes into HTML. One module (`web/data.js`) reads
either the live API or recorded files (`?demo`), so the rest of the page doesn't know which.
**Why.** One origin means no CORS and lets the refresh cookie stay `SameSite=Strict`. A token in
`localStorage` can be read by any script that gets injected; a variable can be too, but only
while that page is open, and the policy plus escaping make injection hard in the first place.
With no framework, nothing needs upgrading and the code is all there is to read. Recorded data
gives screenshots and a public demo with no server running.
**Cost.** No components or type checking: the page logic that matters (times, chart paths, what
needs you) is kept in `web/lib.js` as plain functions, tested with Node's built-in runner. The
font loads from Google Fonts, which sees the visitor's IP address; self-hosting it would remove
that. A reload costs one refresh request.

## 020. Stopping a failing site's checks ends its incident, quietly (29 December 2026)

**Decision.** Pausing a site, or switching off its certificate checks, ends its still-failing
incidents of that kind at that moment, with no alert. The API reports them as
`ended_by: "checks_stopped"`, and the page says "ended without seeing it come back". Settling
incidents (back up, inside the 30-minute window) are left for the usual sweep, which resolves
them and sends "back up" as normal.
**Why.** Without checks, nothing would ever close the incident: it stayed "ongoing" for ever and
kept counting in the badge. A "back up" alert would be a guess, so none is sent, and the alert
code refuses one for any incident that never recovered.
**Cost.** The end reason is read from the times (resolved without recovering) rather than
stored. If another way of ending without recovery is ever added, it will need its own column.

## 021. The incident explainer: Claude Haiku 5.5, evidence from the database only, citations checked (29 December 2026)

**Decision.** One structured-output call to Claude Haiku 5.5 per incident, from a Celery task,
on the second failed check (certificates at once) and on request. The model sees only numbered
evidence PulseCheck recorded and must cite it; an answer citing anything else is stored as a
failure, not shown. Off without `ANTHROPIC_API_KEY`.
**Why.** The owner chose Haiku for cost; the job is short and everything it needs is in the
prompt. Checked citations make "it made that up" detectable, and storing the evidence with the
answer makes every explanation auditable.
**Cost.** A new dependency (`anthropic`, which also moved `httpcore` to 1.0.9). The benchmark's
cases are hand-written, not recorded from production, and the rule-based baseline already gets
the category right on all of them: the model must win on unclear cases and on usefulness.

## 022. The overview answers in sentences, worked out in the browser (31 December 2026)

**Decision.** The overview opens with one sentence on what needs you, and says under its chart
whether speed is normal and where the downtime went. Downtime comes from the down incidents that
overlap the range; a speed change counts at 20% and 20 ms. The day buttons and the uptime tile
are removed. All of it is computed in the page from data it already loads.
**Why.** People open a monitoring page to learn whether anything is wrong; a chart makes them
work that out. With a handful of sites a sentence with a name and a number says more than a
small chart. Computing in the page adds no endpoint and no second copy of the facts.
**Cost.** The page holds wording rules that an email digest or an app would have to repeat; they
move to the API if that happens. Downtime relies on the newest 200 incidents, enough for now.

## 023. A free deployment: an outside schedule starts the checks (31 December 2026)

**Decision.** The live app runs on a free Render web service with Neon's free Postgres. There is no
always-on worker or Redis: a GitHub Actions schedule calls `POST /api/v1/internal/run` every 5
minutes (uptime) and daily (certificates), with a secret token, and `CELERY_EAGER=true` runs the
same Celery tasks in the web process after the answer is sent. Docker Compose and any paid host
keep Celery beat, the worker and Redis, unchanged.
**Why.** The owner has no budget for a background worker yet, and a monitor has to keep checking
around the clock. Free web services sleep when idle; the 5-minute call keeps this one awake, and
Render's free hours cover one service all month. Neon, unlike Render's free Postgres, doesn't
expire after 30 days.
**Cost.** GitHub runs schedules late when it is busy, so checks land every 5 to 15 minutes, not
exactly every 5; the live run (#153) measures the real gap. A round of checks runs in one web
process, which suits dozens of sites, not thousands. Retries of a failed check run at once instead
of after a delay. GitHub pauses schedules after 60 days without commits. Moving to a paid worker
means setting `CELERY_EAGER` off and running beat: no code changes.

## 024. cron-job.org is the live timer; GitHub's schedule is the backup (1 January 2027)

**Decision.** A free cron-job.org job calls `POST /api/v1/internal/run?job=checks` every 5 minutes
with the token. The GitHub Actions schedule stays for the daily certificate run, manual runs and
as a backup, and now retries for about 3 minutes so a cold start doesn't fail it.
**Why.** The first night showed decision 023's cost was far bigger than expected: GitHub ran the
5-minute schedule 3 times in about 10 hours, not every 5 to 15 minutes. Between runs the free
service slept; waking took 72 seconds, and one run gave up on four `502`s. For a monitor, checks
hours apart aren't monitoring. cron-job.org runs on time to the minute, for free, and its calls
keep the service awake.
**Cost.** One more outside service, and one more copy of the token to rotate. If both timers fire
close together, a site gets two checks; alerts can't repeat (each has a unique key). A paid worker
with Celery beat would replace both (see docs/deploy.md).

## 025. Personal access tokens: hashed, scoped, and unable to make more of themselves (1 January 2027)

**Decision.** API keys become personal access tokens (`pc_` + 32 random bytes). The database keeps
only a SHA-256 of each and its first 8 characters; the token is shown once. A token works wherever
a login does, as `Authorization: Bearer`. It has a scope: `read` tokens are refused on anything
but GET; `write` tokens can change things. Tokens expire after 90 days by default, record when
they were last used, and can be revoked. Only a signed-in session can make or revoke tokens. The
migration hashes existing keys and wipes their plain text.
**Why.** Keys were stored and compared as plain text, so anyone who read the database (a backup,
a leaked dump) could use every key. The MCP server (pulsecheck-mcp) needs per-user tokens that
work on the whole API, and an AI assistant holding one should, by default, only be able to look.
SHA-256 is enough because a token has 256 random bits: slow hashes like bcrypt protect guessable
passwords. A fast hash can also be looked up by index.
**Cost.** A lost token can't be recovered, only replaced. The old `key` column stays, empty, so
older code can start after a rollback (decision 010); old keys stop working under that older code.
Recording "last used" is one write per request made with a token.

## 026. Forgot password: one answer for everyone, links from settings, email through Brevo (1 January 2027)

**Decision.** "Forgot password?" emails a link holding a random token (32 bytes): single use,
30 minutes, stored as a SHA-256, carried in the URL fragment (`/#reset=…`). Asking always gets
the same answer, and the lookup, the limit (3 an hour per account, counted in the database) and
the email all run after the answer. The link's address comes from `APP_URL` or Render's
`RENDER_EXTERNAL_URL`, never from the request. Using a link ends every session and cancels the
account's other links. Emails match whatever their capitals. Email goes through Brevo's free SMTP.
**Why.** The owner was locked out of her own account with no way back (#174 added an owner-only
command as a stopgap). The same answer and the after-the-answer work stop the form from telling
anyone which emails have accounts, by words or by timing. Building the link from the Host header
is a known hole: a forged request makes PulseCheck email the real owner a link to the attacker's
server. The fragment keeps the token out of access logs. Redis rate limiting is off on the free
host, so the limit that matters (emails to one inbox) lives in the database. Brevo, not Resend:
without a domain of our own, Resend only sends to the account owner's address; Brevo sends from a
verified single address to anyone, 300 a day free.
**Found going live.** Render's free web services block outgoing ports 25, 465 and 587 (since
September 2025), so sends on 587 timed out before reaching Brevo; Brevo's port 2525 works. And a
sender written without angle brackets (`PulseCheck you@gmail.com`) got Brevo's vague `451 Invalid
from`; `SMTP_FROM` is now checked when the app starts, with the expected format in the error.
**Cost.** Mail sent "from" a Gmail address through another service can land in spam; a domain of
our own fixes it later. Brevo shows the same warning on the sender page. If Render ever blocks 2525
too, the fallback is Brevo's HTTPS API (port 443). The answer can't say "no such account", so a person who mistypes their
email just gets no email. The per-account limit doesn't stop one caller trying many addresses;
that needs per-address limiting once Redis is back.

## 027. Checks say who they are (1 January 2027)

**Decision.** Every check sends `User-Agent: PulseCheck/1.0 (uptime monitor;
+https://github.com/MoigeMatino/pulse-check)`, redirects included.
**Why.** Checks went out as httpx's default, `python-httpx/…`, and some sites refuse generic
clients: Wikipedia answered 403 to it and 200 to a named client, from the same connection. A name
and a link also let a site's owner see what the requests are and allow them.
**Cost.** Sites that block monitors by name can now do so. And it doesn't help where the block is
about the address: Reddit refuses Render's addresses whatever the client says (#176).

## 028. A site that refuses checks is neither up nor down (1 January 2027)

**Decision.** 401, 403 and 429 are recorded as *refused* (`refused` true, `is_up` false). A
refusal opens, closes and extends no incident and sends no alert; it's left out of uptime, the
recent-checks dots and the failed-checks list. The dashboard has a `refusing` status, shown under
"For your information" and not counted as up; the site's page says what it means and what its
owner can allow.
**Why.** Live, reddit.com answered every check from Render with 403 for 12 hours, and PulseCheck
called it down and alerted. It was up: it refuses cloud providers' addresses. False alarms are
how a monitor gets muted, and counting a refusal as "up" would be a guess the other way. 401 and
403 mean the server chose not to serve the check; 429 means it's rate-limiting. 404 and 410 mean
the page is wrong and 5xx the server is failing: those stay down. Recording refusals as not-up
plus a flag keeps every existing reader of `is_up` safe by default: each one that should skip
refusals says so.
**Cost.** A site that really fails with a 403 (a broken login wall, say) shows as refusing, not
down, and alerts nobody; the amber status and the site's note keep it visible. And a site that's
refused for weeks has no uptime for that time, which is honest but can look empty.

## 029. The overview graph compares each site with itself (1 January 2027)

**Decision.** The overview graph no longer shows one line averaged across sites. It draws each
site as a multiple of its own usual time to answer: the median of its good checks at that hour of
the day over the 7 days before the range. A half-hour (or 3- or 12-hour) bucket is *unusual* at
1.5 times its usual and at least 100 ms more. The server works this out (`app/usual_speed.py`,
with Postgres doing the medians) and gives each point `median_ms`, `usual_ms` and `ratio`, and
each site a `speed` summary; the page draws calm sites grey and slow ones amber, named. The "What
changed" panel and the week-earlier comparison (a second API call on every load) are gone: the
graph says the same thing better.
**Why.** The owner asked whether an average is insightful when people care about individual
sites. It isn't: it describes no site, and it hides one site getting much slower. Comparing a
site with itself makes a slow-but-normal site calm and a fast site slowing down visible. Hour of
day, because many sites are slower at busy hours. Medians, because averages sit above the usual
on an ordinary day. The 100 ms floor keeps tiny sites' wobbles out.
**Cost.** A site needs about two days of history before it can be judged. Buckets blur start
times: a slowdown at 11:20 shows as "since 11:30" in the day view. The month view's 12-hour
buckets hide a slowdown of a few hours; the day and week views show it. Hours are UTC, so a
site whose busy hour moves with daylight saving is off by an hour for part of the year.

## 030. Learn when each certificate renews, and say when one is late (1 January 2027)

**Decision.** From the daily certificate checks, the database gives one row per certificate
(expiry date, first seen). A renewal is a certificate whose expiry is more than a day later than
every earlier one; days left at a renewal are rounded to the nearest day. After 2 renewals, a
site's usual point is their median; a certificate 5 or more days past it is *late*, and Needs you
says so. A certificate renewing on time drops out of Needs you until its last 7 days. The
dashboard gets a Certificates section after Your sites (days left, soonest first, with each
usual renewal point) and each site's page its renewal history.
**Why.** The owner's question was what the certificate data could tell people. Expiry reminders
arrive when it's urgent; a broken automatic renewal is visible weeks earlier, from history
PulseCheck already keeps. "Later than every earlier one" stops load-balanced servers with
different certificates from looking like renewals. Two renewals, because one could be a manual
renewal at any time. Rounding, because a certificate replaced at 00:01 with 29 days 23 hours
left was renewed "at 30 days", as renewal tools say. The Certificates list first sat after
Your sites; the owner found that placement odd, so it's now its own page in the side menu
(#201), with a badge counting certificates that want attention, and certificate items under
Needs you link there.
**Cost.** Learning takes two renewals: about four months for a 90-day certificate, two years for
a yearly one. Daily checks come from the GitHub Actions backup timer, which can skip a day; a
renewal only has to be seen once, so that's tolerable. A site whose renewal point varies a lot
(renewed by hand) gets a usual point that means little; the 5-day margin absorbs small drift
only.

## 031. A Certificates page built from what each check already reads (1 January 2027)

**Decision.** The Certificates page (#206) opens with one sentence on what needs you, then the
renewals and expiries due in the next 60 days, a timeline of each site's certificates on one
calendar (today marked, each certificate from first seen to expiry, its usual renewal point
ticked), a heads-up for sites whose next certificate must be shorter, and a table of each
certificate's facts. To fill the table, each daily check now keeps five more things it was
already reading: the issue date, the issuer's organisation, the key, the names covered and the
TLS version. Sites that are up get six distinct colours instead of seven greens.
**Why.** The owner asked for more than a list of days left. Everything on the page comes from the
certificate in hand or the history PulseCheck already keeps: no extra connections, no new
dependency. The heads-up follows the CA/Browser Forum's ballot SC-081 (200 days from 15 March
2026, 100 from 15 March 2027, 47 from 15 March 2029), judged at the site's next expected
renewal, because that's the certificate the limit applies to. The first colours were all
greens: their closest pair was 6.7 apart in CIELAB ΔE, barely more than just noticeable; the
new six are at least 20 apart and at least 60 from amber and coral, and tests hold them to it.
**Cost.** The new fields are empty for checks before this change, so the table says "Not known
yet" until the next daily check. The lifetime of a certificate seen mid-life is only known from
its issue date. The limits are dates in code: if the Forum changes them, the list needs editing.
A site's colour no longer says "up" by itself; the status pill does that.

## 032. The overview draws one ribbon per site, as thick as its time against its usual (1 January 2027)

**Decision.** The overview's graph (decision 029's lines on a "usual" scale) becomes touching
ribbons, one per site in its colour, like cron-job.org's execution history. A ribbon's thickness
in each time slice is the site's median time divided by its usual for that hour (its own median
while learning), kept between 0.2 and 4. Ribbons are stacked calmest at the bottom and slow sites
on top. Amber covers a slow stretch, coral a failed one, and each site is named at the end of
its ribbon. Hovering still gives each site's times.
**Why.** The owner found the line graph showed little: live, before sites had two days of
history, it was one dotted line, and on a healthy day it's a flat bundle. She asked for the look
of cron-job.org's ribbons with no space between them. Stacking raw times would add different
sites' milliseconds into a total that means nothing, so each ribbon's thickness is a ratio to its
own usual; the total height isn't read, the thicknesses are. Calmest first, so a slowdown swells
only its own ribbon and moves none below it. Against its own median while learning, so the graph
shows from the first check.
**Cost.** A site above a slow one still rises with it when several are slow at once. Thickness is
harder to compare by eye than a line's height. The cap at 4× hides how much slower a very slow
site was; the hover and the sentence under the graph say it.

## 033. Grafana's palette, with status and identity kept apart (2 January 2027)

*Colours superseded by decision 034 (#213): the layout stays; the palette is PulseCheck's own again.*

**Decision.** After a UI/UX review (#211) the dashboard uses Grafana's dark theme: canvas
`#111217`, panels `#181b1f`, text `#ccccdc`, primary blue buttons, Inter for tabular numbers.
Green `#73BF69`, orange `#FF9830` and red `#F2495C` mean up, needs a look and down, and appear
nowhere else; a status is always a dot and words. Each site has one colour from Grafana's blues,
purples, cyans and pinks, everywhere and whatever its status. The Certificates page is
restructured so each fact appears once: the answer, four stat tiles, the timeline, the
shorter-certificate notice, one table. The icon rail becomes a labelled sidebar (a labelled tab
bar on a phone), and the avatar opens a profile menu instead of signing you out (#180).
**Why.** The owner wasn't happy with the palette and suggested Grafana's. The review found the
deeper problem: colour meant two things. A site's avatar was its own shade while up and coral
when down, and "amber" meant slow, settling, refusing and late. Grafana's separation (thresholds
for state, a palette for series) fixes that. The site colours are measured: every pair at least
20 apart in CIELAB ΔE, each at least 56 from the three status colours, all readable on the page
(contrast at least 4.5). The Certificates page said the same expiry three times and summed up
nothing. Icons without words make people remember what each one means.
**Cost.** Six site colours from blues to pinks are closer to each other than a full rainbow
would be (the nearest pair is 21.5 apart); the fourth status hue (yellow) is given up to keep
orange and red apart. The sidebar takes 200 px on a wide screen. The old turquoise brand is
gone: the pulse line is green now.

## 034. Grafana's layout, PulseCheck's colours; sites on one turquoise gradient (2 January 2027)

**Decision.** Keep the layout from decision 033 (sidebar, stat tiles, panels, the restructured
Certificates page) but go back to PulseCheck's earlier colours: the near-black frame `#080908`,
panels `#14171a`, the aqua accent `#5ee0c8` for buttons, links and "up", amber `#f2c25b` for
needs a look and soft orange `#ff9a6b` for down (#213). The six site colours become one gradient
from pale mint to deep teal: `#9CFCAC`, `#74F6A6`, `#50EDAE`, `#2EE0BF`, `#25B6BB`, `#24748F`.
Watched sites, in id order, are spread evenly along it; paused sites are grey.
**Why.** The owner liked the new structure but not Grafana's colours, nor sites in blue, purple
and pink: she wanted the earlier look, with sites as shades of one colour as before #206. A
one-hue gradient can't keep pairs as far apart as a mix of hues: the best six turquoise steps
whose lightest step still reads as colour, not grey, manage 9.8 ΔE (the first greens, in no
order, were 6.7). Spreading the sites along the gradient instead of hashing ids keeps a handful
far apart (four sites: steps 1, 3, 4 and 6). A paused site is in no graph, so it gives its step
to the others.
**Cost.** "Up" and the sites share the turquoise family again, so the words beside each status
carry the meaning. Adding or pausing a site can move the others to new steps, and with more than
about four sites neighbours are only 9.8 apart, so the names beside ribbons and bars matter.

## 035. A site's graph shows where its time goes (2 January 2027)

**Decision.** Each HTTP check records four phases of its final request, in milliseconds:
connecting (DNS included), the TLS handshake, waiting (request sent until the answer starts) and
downloading (#203). They're timed with httpcore's `trace` extension, which httpx already
passes through, so no new dependency. The dashboard gives each bucket the median of each phase.
A site's page draws them as stacked ribbons in shades of the site's colour, and this graph
replaces the average-and-slowest line chart. Failed checks move to a strip under the graph:
a bar per slice, grey when all answered, amber when some failed, orange when none did.
**Why.** The overview says a site is slower than usual; this says why. The owner chose one graph
over two (the two had the same shape). Phases are kept for the final request only, since its
answer is the one the check judges and `response_time` already measures it. Medians per phase,
like every other speed figure, so one slow check doesn't move a slice. The strip uses the
status colours' own meanings (amber needs a look, orange down), so a single failure no longer
looks like an outage, and speed and failures stop sharing one space.
**Cost.** The parts' medians add up to roughly, not exactly, the median total; the hover says
so. The dashed "slowest" line is gone from the graph (the value is in the hover and the 95%
tile). Checks from before the migration and ping checks have no phases, so those slices show
one plain band; DNS can't be split from connecting without resolving separately. The dashboard
runs four more median queries per load.

## 036. The overview names sites in its hover; the logo beats when something happens (3 January 2027)

**Decision.** (#216) The overview graph loses the site names at its right edge and its red
failed-checks overlay; the hover box lists each site with its colour, in the order the ribbons
are stacked. "Needs you" starts level with the stat tiles: the headline spans both columns.
Single-column pages are centred in the space beside the nav. The logo's pulse beats once on
arrival, once per refresh, and continuously while a requested load takes over 250 ms.
**Why.** The owner found the edge names untidy and the Certificates page left-aligned on wide
screens. The red overlay only marked slices where every check failed, a sliver nobody saw, and
outages are already the headline. A logo that loops is noise; one that beats when data arrives
says the page is live, and while waiting, that something is happening.
**Cost.** Without a pointer (a glance, a screenshot) the overview doesn't say which ribbon is
which; the cards below and the hover do. With reduced motion the pulse says nothing.

## 037. A click on a graph opens a snapshot of that moment, in a drawer (2 January 2027)

**Decision.** (#218) Clicking a graph (or Enter on it, or a second tap), or a bar in its checks
strip, opens a drawer from the right with that slice: its numbers, each site against its usual,
the failed checks with their errors, and the incidents and alerts in it; on a site's page, every
check with its phases. The overview gains the checks strip. A new `GET /checks?start=&end=`
returns the checks of the caller's sites in a window of at most 12 hours, capped at 2000 rows
with a `truncated` flag. "What happened" reuses the "Today" wording (`incidentEvents`).
**Why.** The owner wanted the hover's "3 checks failed" to lead somewhere: a small dashboard for
a point in time. She chose the drawer over an inline panel. On a wide screen the drawer takes the
side column's place and the page narrows, because an overlay hid the right edge of the graph,
which is where the latest and most interesting slices are. 12 hours is the widest slice (30
days in 60); the cap keeps one answer small.
**Cost.** One more endpoint to secure and test; a second request per snapshot. The demo carries a
day of checks (about 260 KB, loaded only when a snapshot opens), so older demo snapshots have
numbers but no check list. Touch needs two taps, one to see the box and one to open it.
