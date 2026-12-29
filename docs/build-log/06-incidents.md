# 06. Incidents (issue #130)

## In plain words

PulseCheck checks each site every 5 minutes, so one outage produces many failed checks. If each
one sent an alert, an hour's outage would send twelve emails, and people would learn to ignore
them. So this change groups checks into **incidents**: one per problem, from the first failure until
the site has stayed up for 30 minutes. That 30 minutes is the **flapping window**. A site that keeps
bouncing up and down within it stays one incident, which counts the bounces, instead of becoming a
dozen. Alerts (next), the dashboard and the AI explanation all build on this. Along the way, we
found that deleting a website had never worked on the real database once it had any history.

## Plan

Agreed before starting (alerts are M2b):
- An incident opens on the first failed check. Alerts will wait for the user's threshold.
- It closes after the site has stayed up for the flapping window (30 minutes), and reopens if the
  site goes down again inside it.
- An invalid certificate is an incident too; a valid certificate resolves it.
- API for the dashboard: `GET /incidents` and `GET /websites/{id}/incidents`.

## What was done

- **`Incident` model and migration.** It records when it started, the last failure, recovery and
  resolution, `times_down`, `failed_checks`, and the last error and status code. Its state (open,
  recovering, resolved) follows from those times, so it can never disagree with them.
- **`app/incidents.py`** holds the logic in one function, `record_check`, which moves the incident
  along after each check. The uptime and SSL tasks call it in the same transaction that saves the
  log, so a check and its incident are saved together or not at all.
- **The scheduler resolves quiet incidents:** ones still "recovering" for a website that is no
  longer being checked.
- **API:** `GET /incidents` (all your sites, unresolved first, `active_only` to hide resolved ones)
  and `GET /websites/{id}/incidents`. Each incident comes with its website's name and URL, its
  state, and how long it lasted (or has lasted).
- **The isolation suite** refused the new website route until it was added to its list, as designed.
  Alice's site now has an incident, and `/incidents` must show Bob nothing.
- **Deleting a website deletes its history** (decision 014). Postgres refused the delete because
  the logs pointed at the website with no delete rule. The tests didn't notice because SQLite
  ignores foreign keys unless told otherwise; now it's told.

## Results

`make check`: **126 passed** (was 110).

- The incident logic is tested as sequences of checks 5 minutes apart: all good, one failure, a long
  outage, recovery started, the whole window passed, flapping (down, up, down, up, down, up gives
  one incident with `times_down` 3), down again after the window (a new incident), SSL, and
  downtime and SSL kept apart.
- Without the delete rule, the new delete test fails with `FOREIGN KEY constraint failed`, the same
  error Postgres gives.
- The migration was run on a throwaway Postgres 17:
  - before it, deleting a checked website failed with Postgres's foreign-key error;
  - after it, the website, its logs and its incident were deleted, and another site's log stayed;
  - downgrade and re-upgrade were clean.

## What was learned

- A test database that is more forgiving than the real one hides bugs. SQLite's default of ignoring
  foreign keys made a delete look fine for months.
- Deriving the state from timestamps, instead of storing a status column, leaves nothing to keep
  in sync.

## Questions you could be asked

- **What's the difference between a check and an incident?** A check is one question every 5
  minutes. An incident is the story those answers tell: when it broke, how often it bounced, when
  it came back.
- **What is a flapping window and how did you choose 30 minutes?** It's how long a site must stay
  up before an outage counts as over. Shorter means quicker "back up" news and more noise; longer
  means less noise and later news. 30 minutes is a common middle ground, and it's one constant.
- **Why doesn't an SSL incident have a window?** Certificates are checked once a day, so a valid
  certificate the next day is strong evidence it's fixed.
- **How do you keep the incident consistent with the logs?** They're written in the same database
  transaction.
