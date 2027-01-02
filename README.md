# <img src="web/brand/line.svg" width="34" alt=""> PulseCheck: Uptime Monitoring and SSL Management System

> **Status, 31 December 2026: being revamped.** The API, login and the checks work: uptime checks
> run every 5 minutes and certificates are checked daily, with every result saved. Each user's
> websites are kept apart, and checks refuse private addresses. Redis is the only queue, and the
> whole stack has been run end to end. Failed checks are grouped into incidents, which alert by
> email and Slack. The dashboard is built (overview, site pages, incidents, alert settings): open
> `/` after starting the stack, or `/?demo` for recorded sample data. The plan is in
> [docs/build-log/00-revamp-plan.md](docs/build-log/00-revamp-plan.md).

[![A one-minute walk through the PulseCheck demo: the overview, a site, incidents, certificates, the profile menu and alert settings](docs/demo/pulsecheck-demo.gif)](docs/demo/pulsecheck-demo.mp4)

*Recorded sample data. [Watch the MP4](docs/demo/pulsecheck-demo.mp4), or see a [still of the overview](docs/images/dashboard.png).*

## Contents

- [Objective](#objective)
- [Features](#features)
- [Technology Stack](#technology-stack)
- [Architecture & Flow](#architecture--flow)
- [Current Status](#current-status)
- [Getting Started](#getting-started)
- [Testing](#testing)
- [Documentation](#documentation)
- [License](#license)

PulseCheck is a modern, all-in-one tool for monitoring website uptime and SSL certificate health. It provides real-time notifications via email, SMS, and Slack, ensuring you’re always aware of downtime, SSL expirations, or critical issues—so you can respond quickly and keep your services running smoothly.

## Objective
PulseCheck aims to help businesses and individuals maintain their online presence by:
- Minimizing downtime with proactive alerts.
- Tracking SSL certificate expirations and notifying users in advance.
- Offering a centralized API and (planned) dashboard for managing website status and alerts.

## Features
1. **Uptime Monitoring**:
   - Periodically checks website availability.
2. **SSL Monitoring**:
   - Validates SSL certificates using socket-based checks.
   - Logs results with pagination and filtering by validity status.
   - Learns when each certificate usually renews (from the daily history: the expiry date jumps
     forward) and warns when one is late: a stopped automatic renewal shows weeks before the
     expiry reminders matter.
   - A Certificates page: what needs you; four numbers (how many need you, what expires next,
     renewals in the past year, time without a valid certificate); a timeline of every site's
     certificates; a heads-up when the industry's shrinking certificate lifetimes will affect a
     site; and one table with each certificate's status, expiry, next renewal, issuer, TLS
     version, key, names and lifetime.
3. **Incidents**:
   - Groups failed checks into one incident per problem, from the first failure until the site has
     stayed up for 30 minutes (the flapping window), so a site bouncing up and down is one incident.
4. **Alerts**:
   - Email and Slack: one "down" message once a site has been down for your threshold (5 minutes
     by default), one "back up" when it has recovered for good, and certificate reminders 30, 7
     and 1 day before expiry. Never the same message twice. SMS is planned.
5. **Alert preferences**:
   - Switch email or Slack on or off and set how long to wait (0 alerts on the first failed check), with
     `/notification-preferences`.
6. **Dashboard**:
   - A page at `/`: sign in, and the first line says what needs you ("Shop is down. Your other 3
     sites are answering."). Then four numbers, and one ribbon per site (a day, a week or a month), each as thick
     as its time against its own usual, so a slow site swells, in orange, with a sentence saying
     since when; one on where the downtime went; a card per site with its
     own graph; what needs you, what's worth knowing and what happened today; add a site. Refreshes every minute. `/?demo` shows
     recorded sample data.
   - A Grafana-style layout in PulseCheck's own colours (#211, #213): aqua, amber and orange mean
     up, needs a look and down, always beside words; each site keeps its own step on one
     mint-to-teal gradient. A
     labelled sidebar (a tab bar on a phone) and a profile menu (tokens, alerts, change password,
     sign out).
   - `GET /dashboard?range=24h|7d|30d&until=` gives every panel in one call: each site's status
     and since when, uptime %, typical and slow response times, days of certificate left, open
     incidents, chart points and latest checks.
   - Click either graph, or a bar in the checks strip under it, for a snapshot of that half-hour
     (#218): a drawer from the right with the checks, how each site did against its usual, the
     failed checks with their errors and what happened (incidents, alerts). On a site's page it
     lists every check one by one, with where its time went. `GET /checks?start=&end=` serves it:
     at most 12 hours, your own sites only.
   - A page per site (its response time split into where it went: connecting, the secure
     handshake, waiting for the server, downloading; failed checks and incidents; rename, pause,
     delete), an incidents
     page with each one's timeline and alerts, and alert settings (email, Slack, how long to wait).
7. **AI incident explainer**:
   - Claude Haiku 5.5 says what probably went wrong and what to check first, citing the checks it
     relied on; an answer that cites anything it wasn't shown is discarded. Off unless
     `ANTHROPIC_API_KEY` is set (`ant auth login` also works for the benchmark).
   - `python scripts/benchmark_explainer.py` grades it on 18 incidents with known causes, next to
     a free rule-based baseline (`--claude` adds the model; it costs well under a cent).

## Technology Stack
- **Backend**: FastAPI (Python 3.10, as in the Dockerfile)
- **Database**: PostgreSQL (SQLite for testing)
- **Task Queue**: Celery with Redis (also used for rate limiting)
- **SSL Checking**: Python `socket` and `ssl` libraries
- **Notifications**: email over SMTP (Brevo on the live app), Slack webhooks
- **Frontend**: plain HTML, CSS and JavaScript modules served by the API, charts drawn in SVG; no build step
- **Testing**: Pytest on SQLite, no Docker needed; GitHub Actions on every pull request

## Architecture & Flow
PulseCheck uses a modular architecture to ensure scalability and reliability:

- **Monitoring Service**: Uses `socket` to check SSL status and logs results in PostgreSQL.
- **Task Scheduler**: Celery beat queues uptime checks every 5 minutes and SSL checks daily at midnight, through Redis.
- **API Layer**: FastAPI exposes endpoints for SSL checks and log retrieval.
- **Database**: Stores website data and SSL logs (e.g., `SSLLog` table).
- **Notification Service** (Planned): Integrates with Twilio, SES, and Slack for alerts.

### Architecture Diagram
```mermaid
graph TD
    subgraph Frontend
        A[Future Dashboard] -->|API Calls| B[FastAPI Backend]
    end

    subgraph Backend
        B -->|Periodic Tasks| C[Celery Worker]
        B -->|Database Ops| D[PostgreSQL]
        C -->|Task Queue| E[Redis]
    end

    subgraph Monitoring
        F[SSL Checker socket] -->|Logs| D
        G[Uptime Checker HTTP] -->|Logs| D
        C -->|Triggers| F
        C -->|Triggers| G
    end

    subgraph Notifications
        B -->|Alerts| H[Twilio]
        B -->|Alerts| I[Amazon SES]
        B -->|Alerts| J[Slack]
    end

    style A fill:#f9f,stroke:#333
    style B fill:#bbf,stroke:#333
    style C fill:#f96,stroke:#333
    style D fill:#6f9,stroke:#333
    style E fill:#f66,stroke:#333
    style F fill:#9ff,stroke:#333
    style G fill:#9ff,stroke:#333
    style H fill:#69f,stroke:#333
    style I fill:#69f,stroke:#333
    style J fill:#69f,stroke:#333
```

### Flow
1. Users register websites via the API (planned UI).
2. Celery beat schedules uptime checks every 5 minutes and SSL checks daily at midnight, through Redis.
3. SSL status is checked with `socket`, logged in `SSLLog` model, and triggers notifications if needed.
4. API retrieves logs with pagination and filtering.

## Current Status
Built: registration and login with refresh tokens, websites (create, list, search, update,
delete), API keys, rate limiting, SSL and uptime check tasks, and log endpoints with pagination.

How a check decides: an HTTP check follows redirects and counts any final answer below 400 as up.
A timeout is retried, with backoff, before the site is recorded as down. Certificates are read
with a 10-second timeout, and an untrusted certificate is recorded as invalid with the reason.

Keeping users apart: everyone shares one database, every website belongs to a user, and every lookup
is scoped to that user. A website that isn't yours answers 404, like one that doesn't exist.
`tests/test_isolation.py` tries every website route as the wrong user. Checks refuse hosts that
point to private, loopback or reserved addresses (protection against server-side request forgery).

Also built: incidents, email and Slack alerts, the dashboard pages, and the AI incident explainer
(its benchmark against Claude waits on an API key).

Not built yet: SMS alerts.

## Getting Started
### Prerequisites
- Docker and Docker Compose
- Python 3.10 (only to run the tests outside Docker)
- PostgreSQL Production database, with the `uuid-ossp` extension enabled for UUID generation (required for schema)

### Installation
1. Clone the repository:
   ```bash
   git clone https://github.com/MoigeMatino/pulse-check.git
   cd pulse-check
   ```
2. Create your settings from the example, then fill in the values:
   ```bash
   cp .env.example .env
   ```
3. Run with Docker Compose:
   ```bash
   docker compose up --build
   ```
4. Enable the `uuid-ossp` extension in PostgreSQL:
   ```bash
   docker compose exec db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\";"
   ```
5. Apply database migrations:
   ```bash
   docker compose exec app alembic upgrade head
   ```
   The migration that makes URLs unique per user stops, and lists them, if a user has the same site
   twice in different spellings. It never deletes data: remove the duplicates, then run it again.
6. See the alert emails: Mailpit catches every email sent in development, at
   http://localhost:8025. For real email, set `SMTP_*` in `.env` to your provider's settings.

### Usage
Every route is under `/api/v1`. Interactive docs are at http://localhost:8000/docs.

- **What the checks send:** a GET to each site's address (redirects followed, private addresses
  refused), with `User-Agent: PulseCheck/1.0 (uptime monitor; +https://github.com/MoigeMatino/pulse-check)`,
  so a site's owner can recognise and allow it.
- **Forgot password:** `POST /api/v1/auth/password-reset` with `{"email": ...}` emails a link
  (single use, 30 minutes); the page at that link calls `/auth/password-reset/confirm`. The
  answer is the same whether or not the email has an account.
- **Personal access tokens**, for scripts and the MCP server: make one on the **Access tokens**
  page (the key icon), which also gives the command to add the MCP server to Claude Code, or with
  `POST /api/v1/auth/api-keys` (`{"name": "Laptop", "scope": "read"}`; `write` can also change
  things), list them with `GET`, revoke one with `DELETE /api/v1/auth/api-keys/{id}`. The token is
  shown once and stored only as a hash. Use it as `Authorization: Bearer pc_…` on any route.
- **Check SSL Status** (needs a token, sent as `X-API-Key`):
  ```bash
  curl "http://localhost:8000/api/v1/ssl-checks?url=https://example.com" -H "X-API-Key: $API_KEY"
  ```
  Response:
  ```json
  {"valid": true, "expiry_date": "2026-01-15T23:59:59", "days_remaining": 288, "issuer": "DigiCert Global G3 TLS ECC SHA384 2020 CA1", "needs_renewal": false, "error": null}
  ```

- **Get SSL Logs** (needs a login token; website ids are UUIDs):
  ```bash
  curl "http://localhost:8000/api/v1/websites/$WEBSITE_ID/ssl-logs?limit=2" -H "Authorization: Bearer $TOKEN"
  ```
  Response:
  ```json
  {
    "data": [
      {"id": 1, "website_id": "6f1c…", "timestamp": "2025-04-02T00:00:00Z", "valid_until": "2025-06-01T12:00:00Z", "issuer": "Let's Encrypt", "is_valid": true, "error": null}
    ],
    "next_cursor": null,
    "has_next": false
  }
  ```
### Troubleshooting

- Migration Errors: If alembic upgrade head fails:
     - Ensure the `uuid-ossp` extension is installed (see step 4 above).
     - Reset the database with `docker-compose down -v` and retry the installation steps.
- Database Connection: check `POSTGRES_*`, `DB_HOST` and `DB_PORT` in `.env`.

## Testing
Tests need no Docker, Postgres or Redis: they run on an in-memory SQLite database with the
network replaced.
```bash
make install   # once, in a Python 3.10 virtual environment
make check     # pre-commit (black, flake8, isort), pytest, then the page's tests (Node 20+)
```
The page's logic (`web/lib.js`) is tested with Node's built-in runner, no packages: `make test-web`.
`make demo-data` re-records the sample data behind `/?demo`.
Tests marked `xfail(strict=True)` describe known bugs. When a bug is fixed its test passes, strict
mode fails the run, and the marker has to come off, so the list of known bugs cannot go stale.

## Documentation
- [Build log](docs/build-log/README.md): the plan before each milestone, then what was done and why.
- [Decisions](DECISIONS.md): the choices that shape the project, with their reasons.
- [Explainer](docs/explainer.md): how PulseCheck works, in plain words.
- [Senior stories](docs/senior-stories.md): the strongest engineering decisions, told as interview stories.
- [Deploying](docs/deploy.md): the free live deployment (Render, Neon, a GitHub Actions schedule), and how to run it.
- [Wiki](https://github.com/MoigeMatino/pulse-check/wiki).

## License
Licensed under the [MIT License](LICENSE).
