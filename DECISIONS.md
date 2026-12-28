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
