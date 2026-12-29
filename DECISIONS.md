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
