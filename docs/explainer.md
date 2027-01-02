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

## Incidents: one per problem

One outage means many failed checks (one every 5 minutes), so PulseCheck groups them into an
**incident**: a period when something was wrong, from the first failure until the site has stayed
up for 30 minutes. If the site goes down again within those 30 minutes (it's "flapping"), the same
incident carries on and counts the bounces. Alerts, the dashboard and explanations all work on
incidents, so an hour's outage is one story, not twelve messages. An invalid certificate is an
incident too, resolved by the next valid one.

If you pause a site while it's down, its incident ends there, marked as ended because checks
stopped. Nothing is sent: we never saw it come back.

**Refusing checks.** Some sites answer a check with 401, 403 or 429: "you're not allowed", or
"too many requests". The site is there, but won't serve an automated check (Reddit refuses cloud
servers' addresses), so PulseCheck can't tell whether it's up. Those checks are recorded as
*refused*: they open and close no incidents, send no alerts, and are left out of uptime. The
dashboard shows the site as "Refusing checks" under **For your information**, not "Needs you",
and doesn't count it as up. Other errors (404, 500, 503...) still mean down.

## Alerts: telling you, once

Each incident leads to at most a few messages, by email and, if you connect it, Slack:
- **"down",** once the site has been down for your threshold (5 minutes by default);
- **"back up",** when the incident is over (the site stayed up for 30 minutes);
- **for certificates,** "not valid" at once, and reminders 30, 7 and 1 day before expiry.

**Has a certificate's renewal stopped?** Most certificates renew themselves at a steady point:
certbot, for example, replaces a 90-day Let's Encrypt certificate when it has 30 days left.
PulseCheck checks certificates daily and keeps each day's expiry date, so it sees every renewal
(the expiry date jumps forward) and how many days were left at the time. After two renewals it
knows the site's usual point. If a certificate goes 5 days past it without renewing, the
dashboard says "Shop certificate hasn't renewed" under Needs you, weeks before the expiry
reminders would. A certificate that renews itself on time doesn't need you until its last week.
An expiry that goes *backwards* (two servers with different certificates) isn't a renewal. The
**Certificates** page (the shield in the side menu) lists every certificate, soonest to expire
first, with when each usually renews; its badge counts the ones that want attention.

Every message is saved with a key the database keeps unique, so nothing is sent twice. It's saved
in the same step as the check that caused it, and sent just after. If something dies in between,
the scheduler finds it and sends it a few minutes later. In development, Mailpit catches the emails
so you can read them in a browser.

## The dashboard's numbers

For a day, a week or a month, the dashboard shows:
- **Uptime %:** the share of checks that succeeded. With no checks, it shows no number rather
  than a guess.
- **Typical response time:** the median, so half the answers were faster.
- **Slow response time:** the 95th percentile, so 95% of answers were at least this fast. It shows
  what people feel on a bad moment, without one freak answer taking over.
- **Chart points:** about 50 per range. A stretch with no checks is left as a gap.

The database does the counting. Fetching a month of checks to count them in Python took 9 seconds
for 10 sites; counting where the data lives takes under half a second, with identical answers.

## The dashboard page

Open PulseCheck in a browser and the first line answers the question you came with: "Shop is
down. Your other 3 sites are answering." Then four numbers (sites up, uptime, the typical
answer, checks), a graph that answers "is anything unusual?", and two
sentences: which site is slower than usual (and since when), and where the downtime went. A card
per site has its own small response-time graph and says how many of its last 48 checks failed;
paused sites are one line with a "Resume checks" button. On the right: what needs you, what's
worth knowing, and what happened today.

**Each site against its own usual.** An average across sites describes none of them: a 90 ms
site and a 1,500 ms site average to a number neither has, and one site tripling barely moves it.
So the graph draws each site against *its own* usual time to answer, as ribbons (#208): one
ribbon per site, touching, like cron-job.org's execution history. A ribbon's **thickness** is the
site's time divided by its usual, so a site at its usual keeps a steady thickness and a site
twice as slow is twice as thick. Ribbons are stacked calmest at the bottom, so a slow site swells
on top and doesn't lift the others. Amber covers the stretch when a site was slower than usual.
There are no names on the graph: point at it and the box lists every site with its colour, in
the order the ribbons are stacked, top first (#216). Failed checks aren't drawn here: outages are
in the headline, "Needs you" and the sentence on where the downtime went, and each site's page
has the detail. While a site is still learning its usual, its thickness is
against its own median, so it shows from the first check. "Usual" is the
site's median at that hour of the day over the week before, so a site that's always slow, or
always busy at 2 PM, isn't news. A site counts as slower than usual at 1.5 times its usual *and*
100 ms more (40 ms becoming 70 ms is nobody's problem). Until a site has about two days of
history, it's "still learning", and nothing is called slow. Medians, not averages, on both
sides: one slow check shouldn't move a half-hour.

**Hover for the numbers.** Point at either graph (or tap it, or focus it and use the arrow keys)
and a box gives that half-hour's values: on the overview, each site's colour and its time
against its usual, top of the stack first; on a site's page, each part of the check, the typical
and slowest answer, and how many checks failed. A
screen reader hears the same values. The page
refreshes every minute. `/?demo` shows recorded sample data, played through the
real incident and alert code, so anyone can try it without an account. Its Tokens page shows three
made-up tokens (their prefixes start with "demo", and no secret exists behind them), timed by the
recording's clock like everything else; trying to make or revoke one points at the note that
says the demo changes nothing (#202).

**Where the time goes (#203).** A site's page has one graph: its response time, split into the
four parts of a check, stacked in the order they happen. Connecting (including looking up the
address), the secure handshake (setting up https), waiting for the server (from sending the
request until the answer starts), and downloading the rest. So when the overview says a site is
slow, its page says why: a thick *waiting* band is the server working; a thick *connecting*
band is the network or the address lookup. Each check times its parts with httpx's `trace`
hook, which reports as each step starts and ends; after a redirect only the final request
counts, because that's the answer the check judges. Each slice shows each part's median, so
the parts add up to roughly, not exactly, the typical answer. Slices that aren't split (checks
from before 2 January 2027, and ping checks) show their typical time as one plain band. Failed
checks have their own strip under the graph, one small bar per slice: grey when every check
answered, amber when some failed, orange when none did (the site was down, and the ribbons
leave a gap). Before, a full-height orange block marked any slice with a failure, so one
failed check in six looked the same as an outage, and it sat behind the speed it wasn't about. It replaced the old average-and-slowest line: one fact in
one place. The slowest answer is still in the hover box and the "Slow answer (95%)" tile.

**A snapshot of one moment (#218).** The hover says *that* something happened in a half-hour
("3 checks failed"); a click says *what*. Click either graph (tap it twice on a phone, or press
Enter on it), or a bar in the checks strip under it, and a drawer opens from the right, a small
dashboard for that slice: how many checks ran and failed, how each site did against its usual,
each failed check with its error, and what happened (incidents starting and ending, alerts
sent). Earlier and Later step a slice at a time; a line on the graph marks the slice. On a
site's page the drawer lists every check in the slice, one by one, each with a small bar of
where its time went. The overview now has the checks strip too, the same grey, amber and
orange bars as a site's page. On a wide screen the drawer takes the side column's place and the
page narrows beside it, so the graph stays in view; on a phone it covers the page. The numbers
come from a new endpoint, `GET /checks?start=&end=`, which returns the checks of your own sites
in a window of at most 12 hours (the widest slice), capped at 2000 and saying when there were
more. The demo records the last day's checks, so a snapshot older than that says so.

Click a site for its own page: its chart, its failed checks with their errors and its incidents,
and buttons to rename, pause or delete it (Delete sits apart, so it isn't hit by mistake). Its
certificate section has the switch for certificate checks.

**The logo's pulse (#216).** The pulse line in the logo beats only when something happens: once
when you arrive, once each time the data refreshes (so you can see it's live and just checked),
and for as long as you're waiting on the server (signing in, switching Days, Weeks or Months,
opening a page), if that takes more than a quarter of a second. It never loops on its own, and
with reduced motion switched on it stays still.

**Getting around.** A sidebar with a word beside every icon; on a phone, a tab bar along the
bottom, with the words under the icons. Your initial at the top right opens a menu: who is signed
in, access tokens, alert settings, change password (it emails you a reset link) and sign out.
Before #211 that circle signed you out at the first click. The incidents page tells each outage as a timeline
(stopped, bounced, came back, resolved) with the alerts it sent. The alerts page is where you
switch email and Slack on or off, choose how long to wait, and set the Slack webhook.

It is plain HTML, CSS and JavaScript, served by the API itself: no build step and no packages.
The access token is kept in memory only; a reload signs you in again with the refresh cookie.

## The parts

- **The API (FastAPI).** Where you sign up, log in, add websites and read their history. Every route
  is under `/api/v1`.
- **The database (Postgres).** Users, websites, and one row per check: `UptimeLog`, `SSLLog`, and
  `AdHocSSLLog` for one-off checks of sites that aren't saved.
- **The worker (Celery).** Runs the checks in the background, so the API stays fast. A scheduler
  (Celery beat) decides when; Redis carries the jobs from the scheduler to the workers (it is the "broker").
- **Redis.** Carries the background jobs, keeps their results, and counts requests for rate
  limiting on the public one-off SSL check.
- **On the free live app** there is no worker and no Redis. A timer outside the app (cron-job.org,
  every 5 minutes) calls a protected address that starts a round of checks inside the web
  service, and the calls keep the free service awake. A GitHub Actions schedule is the backup: on
  its own it ran far too rarely (3 times in 10 hours). See [docs/deploy.md](deploy.md).

## Explaining incidents

When a site has failed twice in a row (or its certificate fails), PulseCheck gathers what it
recorded about it and numbers each piece: E1 the incident, E2 the last good check, E3 the first
failed check, and so on. Claude Haiku 5.5 reads only that, and answers in a fixed shape: what
happened, the likely cause, what to check first, which pieces it relied on, and how sure it is.
PulseCheck then checks that every piece it cited was really given to it; if not, the answer is
thrown away. The card on the incidents page shows the answer, and the pieces it relied on.

To know whether this is any good, 18 incidents with known causes are graded by code, next to a
few pattern-matching rules that cost nothing. The rules already name the cause right on these
cases, so the model has to earn its place on the unclear ones and on advice a person can act on.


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
Logging out deletes it.

Scripts and AI assistants (the MCP server, pulsecheck-mcp) use a **personal access token** instead:
`pc_` and 43 random characters, sent as `Authorization: Bearer pc_…`. You make one while logged
in, give it a name, choose **read** (it can only look) or **write** (it can also add and pause
sites), and it expires after 90 days unless you choose otherwise. It's shown once: the database
keeps only its hash and its first 8 characters, so you can tell your tokens apart and revoke one.
A token can't make or revoke tokens, so a leaked one can't make more of itself. The **Access
tokens** page makes, lists and revokes them; a new one is shown once, with a Copy button and the
command that adds the MCP server to Claude Code.

**Forgot password?** You give your email and always see the same answer, "if that email has an
account, a link is on its way", so the form can't be used to find out who has an account. The
link works once, for 30 minutes, and PulseCheck keeps only a fingerprint of it. The link's address
comes from PulseCheck's own settings, never from the request, so nobody can trick it into emailing
you a link to their server. Choosing the new password signs you out everywhere.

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
- **Incident:** a period when something was wrong with a site, from start to confirmed recovery.
- **Flapping window:** how long a site must stay up before an outage counts as over (30 minutes).
- **Threshold:** how long a site must be down before you're alerted (5 minutes by default).
- **Webhook:** a private address an app gives you to post messages into it, here a Slack channel.
- **Outbox pattern:** saving "this must be sent" in the database with the change that caused it,
  then sending, and re-sending anything left unsent. Nothing is lost if a process dies in between.
- **Content security policy:** a header telling the browser which scripts a page may run. Ours
  allows only the page's own files, so text slipped into a site name can't run as code.
- **UTC:** the world's reference time. The database stores times in UTC; the page shows them in
  your own time zone.
- **Percentile:** the value below which a share of measurements fall. The 95th percentile response
  time means 95% of answers were at least that fast.
- **Index:** a sorted lookup the database keeps, like a book's index, so it can find one site's
  checks for a week without reading every check ever made.
- **Multitenancy:** many customers (tenants) sharing one system without seeing each other's data.
- **SSRF (server-side request forgery):** tricking a server into fetching something for you,
  usually inside its own network.
- **Expected failure (xfail):** a test we know fails today, kept on purpose to describe a bug.

## Colour: which site, and how it is

Since #211 the dashboard is laid out like Grafana (a sidebar, a row of stat tiles, panels), and
since #213 it wears PulseCheck's own colours again: the near-black frame and aqua accent of the
earlier design. Colour has two jobs:

- **Status colours** say how something is: aqua is up, amber needs a look (slow, settling,
  refusing, a certificate renewal that's late), soft orange is down. They only ever appear beside
  words ("Down · 12 min"), so colour is never the only signal.
- **Site colours** say which site: one gradient of six steps from pale mint to deep teal (#213).
  Watched sites, in id order, are spread evenly along it, so four sites take the 1st, 3rd, 4th
  and 6th steps rather than two neighbours. A site keeps its colour everywhere: its avatar, card
  graph, ribbon and certificate bar, whatever its status. A paused site is grey: it's in no graph.

The site colours are measured, not eyeballed: the closest pair is 9.8 apart in CIELAB ΔE (about
2 is just noticeable; the first greens, in no order, were only 6.7), each step is darker than the
one before, and each is at least 50 from the amber and orange, so no site looks like a warning.
"Up" is aqua from the same family as the sites; that's safe only because a status always has
words beside it. Tests hold all of this. Before #211 a site's avatar turned coral when it went
down, so the same circle meant "Shop" one minute and "down" the next.

## The Certificates page

Restructured in #211 so each fact appears once, in the order you'd ask:

1. **The answer:** what needs you, or that nothing does.
2. **Four numbers:** how many certificates need you, which expires next and when, how many
   renewals happened in the past year (and whether any came after an expiry), and how long any
   site went without a valid certificate.
3. **When each certificate expires:** a timeline of each site's certificates on one calendar
   (today marked; a tick where each usually renews, so a late one is plain to see).
4. **A heads-up** for sites whose next certificate must be shorter.
5. **All certificates:** one table, soonest to need you first: status in words, expiry date and
   days left, next renewal and the past year's record, issuer and connection, lifetime.

Before, the same expiry appeared three times (a "Coming up" list, the timeline's notes and the
table) and nothing summed up the year. The table now carries what "Coming up" said.

The heads-up comes from the CA/Browser Forum, which sets the rules public certificates follow.
Its ballot SC-081 shortens the longest a certificate may last: 200 days from 15 March 2026, 100
from 15 March 2027, 47 from 15 March 2029. Shorter certificates mean more renewals, which only
works if renewal is automatic. PulseCheck checks the date the site's *next* certificate is due,
because that's the one the limit applies to.

The table's facts all come from the daily check: the certificate says who issued it, when, until
when, which names it covers and what key it uses; the connection says the TLS version. Older
checks didn't keep all of these, so the table says "Not known yet" until the next check.
