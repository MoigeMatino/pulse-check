# 22. The Certificates page (#206)

## In plain words

The Certificates page used to be a list of days left. Now it answers "do I need to do
anything?" in one sentence, lists what's coming up in the next two months, and draws every
site's certificates on one calendar, with today marked and a tick where each one usually renews.
So a late renewal is visible at a glance. Below that, a table gives each certificate's facts:
who issued it, how long it lasts, how regularly it renewed this year, whether it ever stopped
being valid, and how the server connects. And because the industry is shortening how long
certificates may last (to 100 days from March 2027), sites that will be affected get a heads-up.

## The plan

1. Backend: each site's certificates of the past year, first seen to expiry.
2. A mock-up of the timeline for the owner. Approved, with a request for more than the timeline.
3. Backend: keep more of what each check reads, and work out each site's facts.
4. A mock-up of the whole page. Approved, with a request for colours you can tell apart.
5. The page, the demo data, tests, screenshots.

## What was done

- `app/renewals.py`: `timeline()` (each certificate that renewed, oldest first, the last year),
  `lifetime_limit()` (the CA/Browser Forum's limits by issue date), `latest_details()` (the
  latest valid check), `invalid_time()` (certificate incidents in the last year, clipped to it)
  and `details()` (the facts). All of it rides on the renewal watch in the dashboard.
- `app/tasks/ssl_checker.py`: `read_certificate` returns a `Certificate`, described by
  `describe()` from the certificate it already had: issue date, issuer organisation, key
  ("ECDSA P-256", "RSA 2048"), names (up to 20) and the connection's TLS version. Migration
  `e5a2c7d9b1f4` adds five nullable columns to `ssllog`.
- `web/lib.js`: `certificateAnswer`, `comingUp`, `certificateTimeline`, `shorterCertificates`,
  `certificateFacts`. `web/app.js` draws them; bars are positioned in percentages, so the
  timeline fits any width. On a phone each row stacks its name and note above the bar, and the
  table becomes a card per site.
- The demo: each site's certificate details; API's certificate now lasts 199 days (a yearly one
  can't be issued any more), so the demo shows the heads-up.
- The six distinct colours for sites that are up (build log 21).

## Why this way

- **Only what's in hand.** Every fact comes from the certificate the check already fetched or
  the history already kept. No second connection, no outside service, no new dependency.
- **The heads-up is judged at the next renewal.** A 199-day certificate is fine today; the one
  that replaces it is the one the 100-day limit applies to. So the date checked is when the next
  one is expected.
- **Earlier certificates end where the next one took over.** They were valid longer, but the
  site stopped serving them, and end-to-end bars read as one history.
- **Colours are measured.** The first set was seven greens. Now there are six colours, each pair
  at least 20 apart in CIELAB ΔE, and tests keep it that way.

## How it was checked

- Python tests (`tests/test_renewals.py`, `tests/test_certificate_details.py`): the timeline,
  the limits on their exact dates, the heads-up only when the next certificate falls after a
  limit, the lifetime from the issue date or from a renewal, the latest valid check winning over
  an older one and a later failure, time without a valid certificate clipped to the past year.
- Certificates in tests are real, made locally with `cryptography`: the older tests' mock
  certificate now has to be one too, so the check is tested as strictly as it runs.
- The migration forwards, backwards and forwards on Postgres 17 in Docker, with the new query.
- Web tests for the answer, coming up, the timeline, the heads-up and the facts; screenshots on
  desktop and phone.

## What I learned

- A page of facts still needs one answer at the top; otherwise people have to add it up.
- A limit that changes by date belongs at the moment it applies, not today.
- "Not known yet" is honest and temporary; guessing a missing value isn't.

## Questions you could be asked

- **Why not connect again to get more detail, like the full chain?** One connection per day is
  enough for these facts; a second would double the load on people's sites for little.
- **How do you know a certificate's lifetime without its issue date?** A renewal is seen within
  a day of being issued (checks are daily), so expiry minus first seen is close. The issue date
  is stored now, so that estimate is only for older history.
- **What happens when the Forum's limits change?** They're three dates in one list; a test pins
  each boundary, so editing the list is a one-line change with a failing test to update.
- **Why colour sites at all?** To tell rows apart at a glance on the timeline and the cards. The
  colour never carries status; amber and coral do, and no site colour is near them.
