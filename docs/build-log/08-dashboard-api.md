# 08. The dashboard API (issue #136)

## In plain words

The dashboard is a page of panels: which sites are up, how reliable they've been, how fast they
answer, how long their certificates have left, plus charts over a day, a week or a month. This step
builds the single request that gives the page all of that at once. Most of the work went into
speed. The first version took 9 seconds to show a month for 10 sites, because it fetched every one
of 86,000 checks and counted them itself. Asking the database to do the counting brought that to
under half a second, and a test run showed the answers were exactly the same.

## Plan

- `GET /dashboard?range=24h|7d|30d`, optionally for one website, scoped to the user like every
  route.
- For each site:
  - status: down, recovering, waiting for its first check, up, or paused;
  - uptime %;
  - typical (median) and slow (95th percentile) response times;
  - days of certificate left;
  - open incidents;
  - about 50 chart points.
- Sites that need attention come first, and a summary covers them all.
- Empty chart buckets stay empty, so the chart shows a gap instead of an invented value.
- Add the index on uptime logs by site and time that the model's TODO asked for.

## What was done

- **`app/dashboard.py`** builds the whole response. Ranges are 24 hours in half-hour buckets, 7
  days in 3-hour buckets, and 30 days in 12-hour buckets, about 50 points each. Buckets line up on
  whole half-hours (or 3 or 12 hours), so a chart doesn't shift when you reload.
- **Percentiles are measured values** (nearest rank). "Slow" means 95% of answers were at least
  this fast. That's more honest than an average, which one very slow answer can drag up.
- **Uptime with no checks is "no number", not 0% or 100%.** A site with no checks in the range still
  shows its last check and error.
- **The isolation suite's guard** used to check only routes with a website id in the path. The
  dashboard takes it as a query parameter, so the guard now covers those too. Taking the dashboard
  out of its list makes the suite fail with "add GET /dashboard?website_id={id} to ROUTES".
- **Index** `ix_uptimelog_website_id_timestamp`, with its migration.
- **The database does the counting** (decision 018), after the timing below.

## Results

`make check`: **184 passed** (was 167). The dashboard tests work numbers out by hand: uptime,
percentiles, which bucket each check lands in, empty buckets, ordering by status, the summary
weighting every check, and certificate warnings.

**Speed, on Postgres 17 with 10 sites × 30 days of checks (86,400 rows):**

| Version | 24 hours | 7 days | 30 days |
| --- | --- | --- | --- |
| Fetch every check as an object, count in Python | 230 ms | 2.2 s | 9.0 s |
| Fetch only the needed columns | 102 ms | 0.9 s | 4.0 s |
| Database counts per bucket | 112 ms | 268 ms | 1.2 s |
| Database also does the percentiles | 74 ms | 161 ms | 434 ms |

At every step the result was compared with the plain-Python version on the same data at the same
moment, and was identical. This comparison was a one-off run on my machine, not part of CI. The migration upgraded, downgraded and re-upgraded cleanly. `EXPLAIN`
shows a single site's range read through the new index.

## What was learned

- **Measure before and after, with realistic data.** The tests passed with a handful of checks;
  only 86,000 rows showed that a month took 9 seconds.
- **Profile before optimising.** The time went into building and parsing rows (each row's website
  id alone cost 1.5 s), not into the arithmetic.
- **A faster version needs proof it's the same version.** Keeping the slow one as a reference and
  comparing outputs made each step safe.
- **The SQLite tests caught a real mistake.** SQLAlchemy 2's `/` divides exactly, so every check
  landed in its own bucket. Integer division needs `//`.

## Questions you could be asked

- **Why median and 95th percentile instead of the average?** The average hides the slow answers
  people actually feel, and one huge outlier distorts it. The median is the typical answer; the
  95th percentile is the slow-but-not-freak one.
- **Why let the database do it?** Moving 86,000 rows into Python to count them is the slow part.
  Counting where the data lives returns about 600 rows instead.
- **How do you know the fast version is right?** Same data, same moment, both versions, compared
  in full: identical for every range. The SQLite tests check the numbers by hand.
- **What happens at 10× the data?** The next step is hourly totals kept by the checks themselves,
  so the dashboard never reads single checks.
