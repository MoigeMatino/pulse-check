# Deploying PulseCheck for free, and running it

The live app runs on Render's free plan with Neon's free Postgres, and a GitHub Actions schedule
starts the checks (decision 023). Everything here is free. Secrets go into Render and GitHub
only, never into git.

## Contents

- [What runs where](#what-runs-where)
- [First deploy](#first-deploy)
- [Check that it works](#check-that-it-works)
- [Day to day](#day-to-day)
- [When something is wrong](#when-something-is-wrong)
- [Moving to a paid worker](#moving-to-a-paid-worker)

## What runs where

- **Render, free web service** (`render.yaml`): the API and the dashboard, from the Dockerfile.
  Migrations run at every start (`alembic upgrade head`).
- **Neon, free Postgres:** the data. One connection string, `DATABASE_URL`.
- **GitHub Actions** (`.github/workflows/scheduled-checks.yml`): every 5 minutes it starts the
  uptime checks, and once a day the certificate checks, by calling
  `POST /api/v1/internal/run?job=checks|ssl` with the `CRON_TOKEN`.
- **No worker and no Redis:** `CELERY_EAGER=true` runs the tasks inside the web service. Rate
  limiting is off without Redis.

## First deploy

1. **Neon:** create a project (region: Europe, Frankfurt, to sit near Render). Copy the
   connection string; it ends in `?sslmode=require`.
2. **A token:** run `openssl rand -hex 32` and keep the result for the next two steps.
3. **Render:** New → Blueprint → choose `pulse-check`. When asked, fill in:
   - `DATABASE_URL`: the Neon string;
   - `CRON_TOKEN`: the token;
   - leave `ANTHROPIC_API_KEY` and the `SMTP_*` values empty for now (the explainer stays off;
     email alerts are recorded as failed, while Slack alerts work).
   Render generates `SECRET_KEY` itself. Wait for the first deploy to go live.
4. **GitHub**, in the repository's Settings → Secrets and variables → Actions:
   - a secret `CRON_TOKEN`, with the same token;
   - a variable `PULSECHECK_URL`, the Render address with no slash at the end, such as
     `https://pulsecheck.onrender.com`.
   The schedule starts on its own within a few minutes.

## Check that it works

- Open the Render address, create an account, and add a site.
- Actions → Scheduled checks → Run workflow (job `checks`): it should finish green.
- Within a minute the site card shows its first check.
- Set a Slack webhook under Alerts, add a site that doesn't exist, and wait for the alert.

## Day to day

- **Deploys:** a merge to `main` deploys once CI passes (`autoDeployTrigger: checksPass`).
- **Logs:** Render → pulsecheck → Logs. Each round logs `schedule_uptime_checks ... succeeded`.
- **Schedule:** Actions → Scheduled checks shows every call and its answer.

## When something is wrong

- **No new checks:** look at the latest Scheduled checks run.
  - `401`: the token in GitHub and in Render differ; set both again.
  - `404`: `CRON_TOKEN` is not set in Render.
  - A timeout: the service was waking up; the next run usually succeeds.
  - No runs at all: `PULSECHECK_URL` is missing, or GitHub paused the schedule after 60 days
    without commits (re-enable it on the workflow's page).
- **The app won't start:** the deploy log shows the error. A database error usually means
  `DATABASE_URL` is wrong or lacks `?sslmode=require`.
- **Roll back:** Render → pulsecheck → Events → pick the last good deploy → Rollback. Migrations
  only add things (decision 010), so older code runs on a newer database.
- **Rotate the token:** make a new one and set it in Render and GitHub; the old one stops working
  as soon as Render restarts.

## Moving to a paid worker

Add a Render background worker running
`celery -A app.core.worker.celery_app worker --beat --loglevel=info`, add Render Key Value
(Redis) and set `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` and `REDIS_URL` from it, remove
`CELERY_EAGER`, and delete the `PULSECHECK_URL` variable so the GitHub schedule stops. No code
changes.
