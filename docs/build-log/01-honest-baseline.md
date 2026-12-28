# 01. An honest baseline (issue #120)

## In plain words

Before fixing anything, we needed tests that run on any computer and tell the truth. Before this
change, most tests failed for boring reasons (wrong addresses, a missing database), which hid the
real problems. Now 36 tests pass on a laptop with nothing else installed, and the six real bugs in
the checks each have a test that describes how the check should behave. Those six are marked as
expected failures, so the automatic checks on GitHub stay green while still showing exactly what is
broken. When a bug is fixed, its test starts passing and the marker has to come off.

## Plan

- Make the suite runnable without Docker, Postgres or Redis.
- Update stale tests; rewrite the task tests so each known bug has one clear test.
- CI on every pull request; `.env.example`; project docs.

## What was done

- **Redis is optional.** `REDIS_URL` is a setting; without it the app starts and rate limiting is
  off (it logs a warning). The rate-limit dependency skips itself when the limiter never started.
- **Settings** are read from `.env` in the repository root (it was `../.env`, the folder above).
- **Test client** uses `base_url=http://testserver/api/v1/`, so test paths stay short and match the
  routes.
- **Task tests** run on the test database: the fixture points the tasks' `SessionLocal` at the same
  in-memory SQLite engine. The network is replaced: a fake certificate for SSL, `httpx.MockTransport`
  for HTTP.
- **Ids from Celery** are strings; the tasks now convert them to `UUID` first (decision 004).
- **Stale tests fixed:** registration used a password the rules now reject; the refresh test
  expected a new token to differ from the old one, which isn't true within the same second; the
  one-off SSL test reached example.com and had no API key.
- **New tests** for the six bugs (strict xfail) and for rejecting an unknown API key.
- **CI** runs `make check` (pre-commit, then pytest) on Python 3.10, as in the Dockerfile.
- **Docs:** `CLAUDE.md`, `DECISIONS.md`, this build log, `docs/explainer.md`, README status and
  Contents.

## Results

`make check`: pre-commit passes; pytest **36 passed, 6 xfailed**. Before: 4 passed, 8 failed,
24 errors (in Docker with Redis running).

## What was learned

- An expected failure passes for any failure. Each one was run with `--runxfail` to see that it
  fails for the reason written on it. One didn't at first: the fake HTTP response never set
  `.elapsed`, a flaw in the test, not the code.
- SQLite and Postgres disagree on string ids, which would have made the tests blame the wrong thing.

## Questions you could be asked

- **Why mark bugs as expected failures instead of fixing them now?** One change, one purpose: this
  change makes the suite trustworthy; the next fixes the bugs, each against a test that was already
  failing for the right reason.
- **What stops an xfail from hiding a new, different failure?** Nothing automatic, which is why each
  was checked by hand with `--runxfail`, and why the fixes come next.
- **Why SQLite in tests when production is Postgres?** Speed and zero setup. The gap is known and
  written down (decision 003); a Postgres job in CI is the fix if it ever bites.
