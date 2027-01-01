# Senior stories: PulseCheck in an interview

The decisions in this project that show senior judgement, each told the way you would tell it out
loud. Every story has five parts:

- **Problem:** what was wrong or at risk.
- **What I did.**
- **Trade-off:** what it cost, and why that was acceptable.
- **Proof:** a number, a test, or a bug that was caught.
- **Expect:** the follow-up questions, with short answers.

Details are in [DECISIONS.md](../DECISIONS.md) (the numbers in brackets) and in the
[build log](build-log/README.md). Keep each story to about two minutes, and lead with the problem.

## Contents

1. [A monitor that can't be turned against us (SSRF)](#1-a-monitor-that-cant-be-turned-against-us-ssrf)
2. [Alerts people don't mute: incidents and the flapping window](#2-alerts-people-dont-mute-incidents-and-the-flapping-window)
3. [Never lose an alert, never send one twice (the outbox)](#3-never-lose-an-alert-never-send-one-twice-the-outbox)
4. [Keeping customers apart (multitenancy)](#4-keeping-customers-apart-multitenancy)
5. [Tests that lie, and making them as strict as production](#5-tests-that-lie-and-making-them-as-strict-as-production)
6. [Let the database count: 9 seconds to under half a second](#6-let-the-database-count-9-seconds-to-under-half-a-second)
7. [AI that has to show its evidence, and is measured](#7-ai-that-has-to-show-its-evidence-and-is-measured)
8. [A dashboard that answers the question](#8-a-dashboard-that-answers-the-question)
9. [Running for $0 a month, and saying what that costs](#9-running-for-0-a-month-and-saying-what-that-costs)
10. [Fewer moving parts: Redis as the only queue](#10-fewer-moving-parts-redis-as-the-only-queue)
11. [A refresh-token bug hiding in "secure" code](#11-a-refresh-token-bug-hiding-in-secure-code)
12. [Known bugs that can't be forgotten](#12-known-bugs-that-cant-be-forgotten)
13. [A demo that runs the real code](#13-a-demo-that-runs-the-real-code)
14. [Working with an AI coding agent, with guardrails](#14-working-with-an-ai-coding-agent-with-guardrails)
15. [Tokens an AI assistant can hold safely](#15-tokens-an-ai-assistant-can-hold-safely)

## 1. A monitor that can't be turned against us (SSRF)

- **Problem:** a monitoring service fetches any URL a user gives it. That makes it a way into our
  own network: a user could point it at the database, Redis, or a cloud metadata address that
  hands out credentials. This attack is called server-side request forgery (SSRF).
- **What I did:** the host name is resolved before a site is saved, before every check, and before
  every redirect a check follows. Private, loopback, link-local, reserved and multicast addresses
  are refused. The certificate check connects to the exact address it vetted. [009]
- **Trade-off:** sites on a private network can't be monitored. One gap is left on purpose and
  written down: the HTTP client resolves the name again when it connects (DNS rebinding). The risk
  is low because a check returns only a status code and a time, never the page. Closing it is
  planned before any feature that returns page content.
- **Proof:** `tests/test_network.py` covers the refused address ranges and redirects that lead to a
  private address.
- **Expect:** "Why check on every run and not only at save?" DNS can change after the site is
  saved. "What is DNS rebinding?" A name that answers with a safe address the first time and a
  private one the second.

## 2. Alerts people don't mute: incidents and the flapping window

- **Problem:** alerting on every failed check sends a message every 5 minutes. Alerting on every
  up/down change floods people when a site flaps. Either way, people learn to mute the alerts, and
  then a monitor is worthless.
- **What I did:** checks feed incidents, one per problem. An incident is resolved only after the
  site has stayed up for 30 minutes. A bounce inside that window reopens the same incident and is
  counted. Alerts go out once the outage passes the user's threshold (5 minutes by default), and
  "back up" is sent only if "down" was sent. [013, 015]
- **Trade-off:** the "back up" message comes 30 minutes after recovery. That is one constant, and a
  common middle ground.
- **Proof:** a site that bounces several times inside the window stays one incident: one "down"
  message and one "back up", with the bounces counted (`times_down`).
- **Expect:** "What is flapping?" Up and down repeatedly in a short time. "Why 30 minutes?" Long
  enough to absorb a bad deploy, short enough to report recovery the same hour.

## 3. Never lose an alert, never send one twice (the outbox)

- **Problem:** sending an email inside the database transaction can announce a check that then
  fails to save. Sending after the commit can lose the alert if the process dies in between.
- **What I did:** the check, its incident and any alert are saved in one transaction. The alert is
  queued after the commit. A sweep re-queues anything still unqueued after 5 minutes. Every alert
  has a unique `dedupe_key`, so a retry can't send it twice. This is the outbox pattern. [016, 015]
- **Trade-off:** in the worst case an alert is up to 5 minutes late. It is never lost.
- **Proof:** the end-to-end run hit exactly this crash. The alert was left pending, and the sweep
  sent it.
- **Expect:** "Exactly-once delivery?" No: at least once from the queue, made safe by the unique
  key. "Why not a distributed transaction?" Too much machinery; the database already records what
  must be sent.

## 4. Keeping customers apart (multitenancy)

- **Problem:** many users share one system, and no user may see another user's sites, checks or
  incidents.
- **What I did:** one shared database in which every row is owned. Every query is filtered by the
  owner at the data-access layer. Another user's site answers 404, not 403, so its existence isn't
  revealed. [008]
- **Trade-off:** isolation relies on the code always filtering. A separate database per tenant
  would be stronger but is far costlier to run. Row-level security in Postgres is the next step if
  it's ever needed.
- **Proof:** `tests/test_isolation.py` tries every website route as another user, and fails if a
  new route is missing from its list, so a forgotten filter can't slip in unnoticed.
- **Expect:** "Silo or pool?" Pool, for cost. "Why 404 and not 403?" A 403 confirms the thing
  exists.

## 5. Tests that lie, and making them as strict as production

- **Problem:** the test database session kept objects readable after commit; production's doesn't.
  So a bug that crashed every alert in production passed every test. Earlier, SQLite had silently
  ignored foreign keys in the same way.
- **What I did:** test sessions now expire objects on commit, as production's do, and SQLite
  enforces foreign keys. A test that queues a background task fails unless it replaces that task,
  so tests never reach real services. [017, 014]
- **Trade-off:** none found. Every test passed unchanged once the real bug was fixed.
- **Proof:** the first end-to-end run found the bug, and the stricter setup now catches that kind of
  bug.
- **Expect:** "What did you learn?" A forgiving test setup is a bug factory. Make tests as strict
  as production, and run end to end at least once before calling anything done.

## 6. Let the database count: 9 seconds to under half a second

- **Problem:** the first dashboard fetched a month of checks into Python to count them. For 10
  sites that took 9 seconds.
- **What I did:** grouping and counting moved into SQL, where the data lives. Each range comes back
  as about 50 chart points. [018]
- **Trade-off:** the SQL is more involved than a Python loop, and SQLite (the tests) and Postgres
  (production) differ in places. The migrations and an end-to-end run were checked on Postgres 17.
- **Proof:** under half a second, with identical answers, checked by comparing the outputs.
- **Expect:** "What next at scale?" Pre-computed rollups (planned in M6) or TimescaleDB.

## 7. AI that has to show its evidence, and is measured

- **Problem:** "AI explains your outage" is easy to demo and easy to get wrong. A confident wrong
  answer during an outage is worse than none.
- **What I did:** the model sees only numbered evidence that PulseCheck recorded (E1, E2...) and
  must cite it. Code checks the citations, and an answer that cites anything it wasn't shown is
  stored as a failure, not shown. It uses structured output, the cheap Haiku model, and one call
  per incident. It is off without an API key. [021]
- **Trade-off:** a rule-based baseline that costs nothing already gets the category right on all
  18 hand-written cases. I said so in the docs. The model has to earn its place on unclear cases
  and on how useful its answers are.
- **Proof:** an 18-case benchmark: answered, right cause, cites the deciding evidence, calibrated.
  Baseline: 100% answered, 100% right cause, 89% cites, 83% calibrated. The Claude run follows
  (#154).
- **Expect:** "How do you stop hallucinations?" Closed evidence, checked citations, discard on
  failure. "Why a baseline?" Without one you can't tell whether the AI adds anything.

## 8. A dashboard that answers the question

- **Problem:** people open a monitor to learn whether anything is wrong. A chart makes them work it
  out.
- **What I did:** the first line answers ("Shop is down. Your other 3 sites are answering."), with
  sentences for speed and downtime. A speed change counts only at 20% and 20 ms. The day buttons
  and the uptime tile were removed because they repeated other things on the page. [022]
- **Trade-off:** the wording rules live in the page. They move to the API if an email digest or an
  app ever needs them.
- **Proof:** the first browser check caught a bug the unit tests missed. The page said "down 12
  minutes" at the top and 29 in the summary, because the range ends at the close of its last
  bucket. Ongoing outages now stop at "now", and a test pins that case.
- **Expect:** "Why 20% and 20 ms?" A single percentage flags a 30 ms site that became 45 ms.

## 9. Running for $0 a month, and saying what that costs

- **Problem:** a monitor must run around the clock. Free hosts sleep when nobody is using them, and
  background workers cost money.
- **What I did:** on the free deployment, an outside timer calls a token-protected endpoint every
  5 minutes, and that endpoint starts one round of checks in the web process. The call also keeps
  the free web service awake. Celery and Redis stay for Docker and for any paid host. (#152)
- **What went wrong first:** the timer was a GitHub Actions schedule. GitHub's docs say schedules
  can run late when it's busy. On the first night it ran 3 times in about 10 hours instead of
  about 120, so the service slept, woke in 72 seconds, and one run gave up on four 502s. I found
  it by reading the run history the next morning, before trusting any numbers from the live run.
  cron-job.org is now the main timer, on time to the minute and free; GitHub's schedule is the
  backup and retries long enough to survive a cold start. [024] (#168)
- **Trade-off:** one more outside service and one more copy of the token. Two timers can fire
  together; that's an extra check row, and alerts can't repeat (story 3). A round must finish
  inside the web process, which suits dozens of sites, not thousands. One setting switches back
  to Celery beat when there's budget.
- **Proof:** the run history (3 runs in 10 hours), and the measured gap between checks, published
  with the live run (#153).
- **Expect:**
  - "Why not just poll harder from GitHub?" The schedule itself was being skipped; more retries
    inside a run can't fix runs that never start.
  - "How would you have caught it sooner?" Alert on the gap between checks: a monitor should
    watch itself. That's the false-alarm and latency work in #153.
  - "Would you ship this to customers?" Not as is. It is the right cost for a portfolio, and the
    upgrade path is one setting.

## 10. Fewer moving parts: Redis as the only queue

- **Problem:** the project ran RabbitMQ and Redis, two systems to run, secure and monitor.
- **What I did:** Redis became the only Celery broker and result store, and RabbitMQ was removed.
  [011]
- **Trade-off:** RabbitMQ has stronger delivery guarantees. The outbox and the sweep (story 3)
  cover what matters here.
- **Expect:** "When would you go back to RabbitMQ?" When routing gets complex, or when delivery
  guarantees matter more than the database can provide.

## 11. A refresh-token bug hiding in "secure" code

- **Problem:** refresh tokens were hashed with bcrypt, which is salted, so the same token hashes
  differently every time. The only way to find a token was to check them one by one, and the code
  checked only the first. Refresh worked for one user at most.
- **What I did:** tokens are 32 random bytes, stored as SHA-256 and found by that hash through an
  index. [007]
- **Trade-off:** existing users had to log in again, once.
- **Expect:** "Isn't unsalted SHA-256 weak?" For passwords, yes. For a random 32-byte token it is
  safe: there is nothing to guess.

## 12. Known bugs that can't be forgotten

- **What I did:** each known bug got a test describing the correct behaviour, marked as a strict
  expected failure. CI stays green, the bugs stay visible, and the run fails as soon as a bug is
  fixed, so the marker has to come off. [002]
- **Expect:** "Couldn't it pass for the wrong reason?" Yes. Each one was run with `--runxfail` to
  confirm it fails for the stated reason.

## 13. A demo that runs the real code

- **What I did:** `/?demo` shows data recorded by running a simulated month through the real
  incident and alert code, not hand-made fixtures. Anyone can try it without an account, and the
  same recording drives the demo video (`make video`).
- **Expect:** "Why not fake data?" Fake data shows what you hope; recorded data shows what the code
  does.

## 14. Working with an AI coding agent, with guardrails

- **What I did:** the project has written rules the agent must follow. No new dependencies without
  approval. Never weaken a test or change expected answers to make a run pass. Never read secrets.
  One issue per branch, and a pull request that I review and merge. A decision log and a build log
  for every milestone. A plan before each milestone, and a browser check before calling user
  interface work done.
- **Why it matters:** it shows I can direct AI-assisted work at a senior level. I set the
  constraints, review the trade-offs and own the result.
- **Expect:** "What did the agent get wrong?" Examples: the ongoing-outage bug (story 8), and a
  test that once queued to a real Redis (story 5). Both were caught by the checks the rules
  require.

## 15. Tokens an AI assistant can hold safely

- **Problem:** API keys were stored in plain text (the code even had a note: "maybe think of
  hashing this in future"), so a leaked database meant every key worked. And the MCP server would
  hand a key to an AI assistant, which shouldn't be able to change things by default.
- **What I did:** personal access tokens. Only a SHA-256 and the first 8 characters are stored;
  the token is shown once. Scopes: `read` tokens are refused on anything but GET. Tokens expire
  (90 days by default), record their last use, and can be revoked. Only a signed-in person can
  make or revoke tokens, so a leaked token can't make more of itself. [025] (#170)
- **Trade-off:** a lost token can only be replaced. I kept the old column, emptied, so a rollback
  still starts (older code can't use the old keys, which is the safe failure).
- **Proof:** 13 tests, one per rule. Running the migration on a real Postgres with an old key in
  it caught a bug the SQLite tests couldn't: it wiped the key before making the column nullable,
  so it would have failed on any database that had keys. It also now survives upgrade, downgrade
  and upgrade again without deleting a row.
- **Expect:**
  - "Why SHA-256 and not bcrypt?" Bcrypt is slow on purpose, to protect passwords people can
    guess. A token has 256 random bits, so a fast hash is safe, and it can be looked up by index.
  - "Why not OAuth?" It's the next step, for claude.ai's connectors. Tokens come first: simpler,
    and they're what Claude Code and scripts use.
