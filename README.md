# PulseCheck - Uptime Monitoring and SSL Management System

> **Status, 28 December 2026: being revamped.** The API, login and the check tasks are built.
> Six known bugs stop the checks from working end to end (uptime checks are never scheduled, and
> SSL results are not saved correctly). Each one has a test that is marked as an expected failure,
> so CI shows exactly what is broken. Fixes come next, then alerts, then a dashboard. The plan is in
> [docs/build-log/00-revamp-plan.md](docs/build-log/00-revamp-plan.md).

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
3. **Real-Time Alerts** (In Progress):
   - Sends notifications via SMS, email, and Slack for detected issues.
4. **Customizable Alerts** (Planned):
   - Set alert thresholds and notification preferences.
5. **Dashboard** (Planned):
   - View status history, SSL expiry dates, and alerts.

## Technology Stack
- **Backend**: FastAPI (Python 3.10, as in the Dockerfile)
- **Database**: PostgreSQL (SQLite for testing)
- **Task Queue**: Celery with RabbitMQ
- **SSL Checking**: Python `socket` and `ssl` libraries
- **Notifications**: Twilio (SMS), Amazon SES (email), Slack SDK
- **Frontend**: planned: a dashboard in plain HTML and JavaScript, served by the API
- **Testing**: Pytest on SQLite, no Docker needed; GitHub Actions on every pull request

## Architecture & Flow
PulseCheck uses a modular architecture to ensure scalability and reliability:

- **Monitoring Service**: Uses `socket` to check SSL status and logs results in PostgreSQL.
- **Task Scheduler**: Celery runs periodic SSL checks daily at midnight, managed via RabbitMQ for queuing.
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
        C -->|Task Queue| E[RabbitMQ]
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
2. Celery schedules daily SSL checks at midnight using RabbitMQ.
3. SSL status is checked with `socket`, logged in `SSLLog` model, and triggers notifications if needed.
4. API retrieves logs with pagination and filtering.

## Current Status
Built: registration and login with refresh tokens, websites (create, list, search, update,
delete), API keys, rate limiting, SSL and uptime check tasks, and log endpoints with pagination.

Known bugs, each with an expected-failure test in `tests/test_tasks.py`:
- Uptime checks are never scheduled: the schedule names a task that does not exist.
- Every HTTP uptime check is recorded as down: the request goes to a host name without a scheme.
- A non-200 answer crashes the uptime check instead of recording it as down.
- SSL checks of saved websites are recorded as invalid, and one-off SSL checks are never saved.

Not built yet: alerts (email, Slack, SMS), incidents, and the dashboard.

## Getting Started
### Prerequisites
- Docker and Docker Compose
- Python 3.11+
- RabbitMQ Message broker for Celery tasks (e.g., via `docker run -d -p 5672:5672 rabbitmq:3`)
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

### Usage
Every route is under `/api/v1`. Interactive docs are at http://localhost:8000/docs.

- **Check SSL Status** (needs an API key from `POST /api/v1/auth/api-keys`):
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
make check     # pre-commit (black, flake8, isort), then pytest
```
Tests marked `xfail(strict=True)` describe known bugs. When a bug is fixed its test passes, strict
mode fails the run, and the marker has to come off, so the list of known bugs cannot go stale.

## Documentation
- [Build log](docs/build-log/README.md): the plan before each milestone, then what was done and why.
- [Decisions](DECISIONS.md): the choices that shape the project, with their reasons.
- [Explainer](docs/explainer.md): how PulseCheck works, in plain words.
- [Wiki](https://github.com/MoigeMatino/pulse-check/wiki).

## License
Licensed under the [MIT License](LICENSE).
