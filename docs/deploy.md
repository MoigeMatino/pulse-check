# Deploying PulseCheck for free, and running it

The live app runs on Render's free plan with Neon's free Postgres; cron-job.org starts the checks
every 5 minutes, with a GitHub Actions schedule as the backup (decisions 023 and 024). Everything here is free. Secrets go into Render and GitHub
only, never into git.

## Contents

- [What runs where](#what-runs-where)
- [First deploy](#first-deploy)
- [Check that it works](#check-that-it-works)
- [Day to day](#day-to-day)
- [When something is wrong](#when-something-is-wrong)
- [Locked out of an account](#locked-out-of-an-account)
- [Moving to a paid worker](#moving-to-a-paid-worker)

## What runs where

- **Render, free web service** (`render.yaml`): the API and the dashboard, from the Dockerfile.
  Migrations run at every start (`alembic upgrade head`).
- **Neon, free Postgres:** the data. One connection string, `DATABASE_URL`.
- **cron-job.org, free** (the main timer): every 5 minutes it calls
  `POST /api/v1/internal/run?job=checks` with the `CRON_TOKEN`. Those calls also keep the free
  service awake.
- **GitHub Actions** (`.github/workflows/scheduled-checks.yml`, the backup): the certificate
  checks once a day (`job=ssl`), uptime rounds when GitHub gets to them, and manual runs. GitHub
  skips most runs of a 5-minute schedule, which is why it isn't the main timer.
- Two rounds close together do no harm: a check is one more row, and each alert has a unique key,
  so none is sent twice.
- **No worker and no Redis:** `CELERY_EAGER=true` runs the tasks inside the web service. Rate
  limiting is off without Redis.

## First deploy

1. **Neon:** create a project (region: Europe, Frankfurt, to sit near Render). Copy the
   connection string; it ends in `?sslmode=require`.
2. **A token:** run `openssl rand -hex 32` and keep the result for the next two steps.
3. **Render:** New → Blueprint → choose `pulse-check`. When asked, fill in:
   - `DATABASE_URL`: the Neon string;
   - `CRON_TOKEN`: the token;
   - leave `ANTHROPIC_API_KEY` empty for now (the explainer stays off);
   - email (alerts and "Forgot password?"), with Brevo's free plan: verify a sender address in
     Brevo, make an SMTP key under SMTP & API, then set `SMTP_HOST=smtp-relay.brevo.com`,
     `SMTP_PORT=2525`, `SMTP_USER` (the SMTP login Brevo shows, not your email), `SMTP_PASSWORD`
     (the key) and `SMTP_FROM` as `PulseCheck <the verified address>`: with the angle brackets,
     without quotes (PulseCheck won't start otherwise, and says so in the deploy log). **Port
     2525, not 587:** Render's free web services block outgoing 25, 465 and 587, so a send on 587
     just times out; Brevo also listens on 2525. Left empty, email alerts are recorded as failed
     (Slack still works) and reset emails aren't sent;
   - optionally `APP_URL`, the app's public address, for links in emails. Render's own address
     is used when it's empty.
   Render generates `SECRET_KEY` itself. Wait for the first deploy to go live.
4. **GitHub**, in the repository's Settings → Secrets and variables → Actions:
   - a secret `CRON_TOKEN`, with the same token;
   - a variable `PULSECHECK_URL`, the Render address with no slash at the end, such as
     `https://pulsecheck.onrender.com`.
   The backup schedule starts on its own, when GitHub gets to it.
5. **cron-job.org** (free account): Create cronjob.
   - URL: the Render address followed by `/api/v1/internal/run?job=checks`;
   - schedule: every 5 minutes;
   - Advanced → Request method: `POST`; Headers: `Authorization` with the value
     `Bearer ` followed by the token (one space after `Bearer`);
   - turn on notifications for failures if you want an email when calls fail.
   Save, then "Test run": it should answer `202` with `{"job":"checks","status":"started"}`.

## Check that it works

- Open the Render address, create an account, and add a site.
- Actions → Scheduled checks → Run workflow (job `checks`): it should finish green.
- Within a minute the site card shows its first check.
- Set a Slack webhook under Alerts, add a site that doesn't exist, and wait for the alert.

## Day to day

- **Deploys:** a merge to `main` deploys once CI passes (`autoDeployTrigger: checksPass`).
- **Logs:** Render → pulsecheck → Logs. Each round logs `schedule_uptime_checks ... succeeded`.
- **Schedule:** cron-job.org → the job's History shows every call and its answer; Actions →
  Scheduled checks shows the backup's.

## When something is wrong

- **No new checks:** look at the cron-job.org job's History, then the latest Scheduled checks run.
  - `401`: the token in GitHub and in Render differ; set both again.
  - `404`: `CRON_TOKEN` is not set in Render.
  - A timeout or `502`: the service was waking up (it took 72 seconds once); the next call, five
    minutes later, finds it awake.
  - No runs at all: `PULSECHECK_URL` is missing, or GitHub paused the schedule after 60 days
    without commits (re-enable it on the workflow's page).
- **The app won't start:** the deploy log shows the error. A database error usually means
  `DATABASE_URL` is wrong or lacks `?sslmode=require`.
- **Debugging queries:** `SQL_ECHO=true` prints every SQL statement with its values. Use it
  locally only: the values include emails and password hashes, so it stays off on the live app.
- **Roll back:** Render → pulsecheck → Events → pick the last good deploy → Rollback. Migrations
  only add things (decision 010), so older code runs on a newer database.
- **Rotate the token:** make a new one and set it in Render and GitHub; the old one stops working
  as soon as Render restarts.

## Locked out of an account

First try **Forgot password?** on the sign-in page: it emails a link (see decision 026).
Render's logs say `Password reset email accepted by the mail server`, or why it failed.
If email isn't working, whoever has the database address sets a password from their own
terminal, in the repo:

```bash
uv run --no-project -p 3.10 --with-requirements requirements.txt python scripts/set_password.py
```

It asks for the database address (Neon → Connect; or set `DATABASE_URL`), the email,
and the new password twice, all but the email hidden. The password follows the
sign-up rule (8+ characters, with upper, lower and a digit). It ends the account's
sessions and prints nothing secret. The first run takes a minute while uv installs
the requirements.

## Moving to a paid worker

Add a Render background worker running
`celery -A app.core.worker.celery_app worker --beat --loglevel=info`, add Render Key Value
(Redis) and set `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` and `REDIS_URL` from it, remove
`CELERY_EAGER`, and delete the `PULSECHECK_URL` variable so the GitHub schedule stops. No code
changes.
