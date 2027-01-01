# 19: Certificate renewals and the runway

Date: 2027-01-01. Issue #192.

## In plain words

A website's security certificate expires every few months, and most sites renew theirs
automatically. When that automation breaks, nobody notices until the expiry reminders arrive, or
the site breaks. PulseCheck already checks every certificate daily, so it can see each renewal
happen and learn when a site usually renews. If a certificate goes well past that point without
renewing, the dashboard says so, weeks early. A new Certificates section lists every certificate,
soonest to expire first.

## Plan

1. Backend: find renewals in the daily history, learn each site's usual point, judge the current
   certificate (learning, on track, late, unknown). Test on SQLite, check on Postgres.
2. Check in with the owner on the look (she chose: Needs you, a Certificates section under Your
   sites, and the renewal history on the site's page).
3. The page, a year of demo certificate history, screenshots, docs.

## What was done, why and how

- **`app/renewals.py`.** The database groups the daily checks into one row per certificate. A
  renewal is an expiry later than every earlier one, so servers behind a load balancer with
  different certificates don't look like renewals. The usual point is the median days left over
  at least two renewals; 5 days past it is late.
- **Postgres and SQLite agree** on 1,404 generated daily checks, including alternating
  certificates.
- **Needs you** says "Shop certificate hasn't renewed. Usually renews with about 30 days left.
  Check its automatic renewal." A certificate renewing on time leaves Needs you until its
  last week: it's handling itself.
- **Certificates section** after Your sites: a bar of days left (a full bar is 90 days), the
  days, and when it usually renews. Grey unless late or close to expiry without an on-track
  renewal; invalid first. Sites with checks off get one quiet line.
- **Site page:** "Usually renews with about 30 days left. On track." and each renewal, newest
  first, with its issuer.
- **Demo:** a year of daily certificate checks before the uptime history: Shop and Blog renew
  at 30 days left, Docs did until its last renewal didn't, API has a yearly certificate and is
  still learning.

## What was learned

- The demo showed "usually renews with about 29 days left" for certificates renewed at 30: a
  check at 00:01 sees 29 days and 23 hours, and whole days round down. Days at a renewal are
  now rounded to the nearest day.
- My own test expectation was wrong (two renewals in 200 days instead of three); the code was
  right. Working the numbers out by hand before writing the assertion would have caught it.

## Questions you could be asked

**Why not just rely on the expiry reminders?**
They tell you when it's urgent. A broken renewal is visible as soon as the usual renewal day
passes, usually 30 days before expiry, which is time to fix it calmly.

**What if a site renews by hand at random times?**
Its usual point means little, and it may be flagged early or late. The history on the site's
page shows the pattern, so the owner can judge; the expiry reminders still apply.

**Why group in the database?**
A year of daily checks is 365 rows per site; one row per certificate is four or five. The
grouping is one `GROUP BY` that both databases run the same way.

## Follow-up: a page of their own (#201)

At the bottom of the overview, the Certificates list felt out of place: it's reference, not the
first thing you look for. It's now a page in the side menu (a shield), like Incidents and Access
tokens, with an amber badge counting certificates that want attention (late, invalid, or close to
expiry without an on-track renewal). Certificate items under Needs you open that page. The
overview is back to its question: is everything up, and is anything slow?
