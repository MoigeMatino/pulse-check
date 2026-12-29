# 05. Redis as the only queue (issue #125)

## In plain words

PulseCheck's background work (the checks) is handed out through a queue. It used two separate
services for that: RabbitMQ for the queue, and Redis for everything else. Now Redis does both, so
there's one service fewer to run. While testing the whole system for real, for the first time, we
found that it no longer started at all on a fresh computer: the database image had moved to a new
major version that refuses the old setup. That is fixed too, and the full system was run end to
end. A site was added, the scheduler picked it up, and the result was saved.

## Plan

- Celery on Redis; remove RabbitMQ from Compose, the example settings, the README and the explainer.
- Use `DB_PORT` in the database URL (build log 00, bug 14).
- Done when `docker compose up` runs the API, worker and beat with Redis and Postgres only, and a
  check is scheduled, runs and is saved.

## What was done

- **Celery uses Redis** (decision 011): database 1 for the queue, 2 for results; rate limiting keeps 0.
- **RabbitMQ is removed** from Compose; the worker and beat wait for Redis and Postgres to be healthy.
- **Redis is no longer published on the host's port 6379.** Only the containers need it, it has no
  password, and the port clashed with another Redis on the machine used for testing.
- **Postgres is pinned to 17** (decision 012). The unpinned image had become 18, which refuses the
  volume layout, so the stack failed to start.
- **`DB_PORT` is used** in the app's database URL and in `alembic.ini`, with a test.

## Results

- `make check`: **110 passed**.
- **End to end, on a copy of the branch** with throwaway settings (never the real `.env`):
  - Compose started five containers (API, worker, beat, Postgres, Redis), with no RabbitMQ.
  - Migrations ran on a fresh database. A user registered, logged in and added `https://example.com`.
    `https://localtest.me`, a real public name that points to 127.0.0.1, was refused with 422.
  - A manual SSL check recorded a valid certificate (Cloudflare TLS Issuing ECC CA 3, expires
    22 February 2027) and updated the website's expiry date.
  - At the next 5-minute tick, beat sent `schedule_uptime_checks`, which queued one check. The
    worker recorded **up, HTTP 200, 826 ms**.
  - The stack, its volumes and images were removed afterwards.

## What was learned

- Unit tests can't tell you the system starts. The Postgres 18 change broke nothing in the code; it
  broke `docker compose up`. Pin images, and run the whole thing now and then.
- This is the first time every check has run for real, through the scheduler, on the real
  database. M1 is done.

## Questions you could be asked

- **Why drop RabbitMQ?** Redis was already needed; one service fewer to run and secure. At a check
  per site every 5 minutes, RabbitMQ's routing and delivery guarantees don't earn their keep.
- **What do you lose?** A task taken by a worker that dies is redelivered only after an hour. A check
  that runs again in 5 minutes doesn't need it sooner.
- **How did you test it end to end without touching your real settings?** A copy of the branch in a
  scratch folder, with its own throwaway `.env` and its own Compose project, removed afterwards.
