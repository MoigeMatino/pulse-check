import re

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ADDRESS = r"[^@\s<>\"]+@[^@\s<>\"]+\.[^@\s<>\"]+"
# "alerts@example.com", "<alerts@example.com>" or "PulseCheck <alerts@example.com>"
SENDER = re.compile(rf"(?:{ADDRESS}|(?:[^<>\"]*\S )?<{ADDRESS}>)")


class Settings(BaseSettings):
    # The database: either one URL (hosted Postgres such as Neon gives one,
    # often with ?sslmode=require), or the parts, as Docker Compose sets them.
    database_url: str | None = None
    postgres_db: str | None = None
    postgres_user: str | None = None
    postgres_password: str | None = None
    db_host: str | None = None
    db_port: str | None = None
    secret_key: str
    encryption_algo: str
    # Print every SQL statement with its values. Off by default: the values
    # include emails and password hashes, which don't belong in logs. Turn on
    # only for local debugging.
    sql_echo: bool = False
    # Optional: without it the app starts and rate limiting is switched off,
    # which is what the tests and local runs without Docker want.
    redis_url: str | None = None

    # Email alerts over SMTP, with any provider (SES, Mailgun, Gmail...). In
    # Docker Compose, Mailpit catches them: http://localhost:8025. Without
    # SMTP_HOST, email alerts are recorded as failed with the reason.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = True
    smtp_from: str = "PulseCheck <alerts@pulsecheck.local>"

    # Where the web app lives, for links in emails (password reset). Taken from
    # settings only, never from a request's Host header, which a caller controls.
    # Render sets RENDER_EXTERNAL_URL by itself; APP_URL overrides it.
    app_url: str | None = None
    render_external_url: str | None = None

    # The AI incident explainer (app/explainer). Without a key it is off:
    # nothing is sent anywhere and incidents simply have no explanation.
    anthropic_api_key: str | None = None
    explainer_model: str = "claude-haiku-5-5"
    explainer_effort: str = "medium"

    # Lets a scheduler outside the app start the periodic jobs through
    # POST /api/v1/internal/run (decision 023). Unset, that route is off.
    cron_token: str | None = None

    # Read from the repository root; Docker Compose passes the same values as
    # environment variables, which take precedence.
    @field_validator("smtp_from")
    @classmethod
    def check_sender(cls, value: str) -> str:
        """Mail servers refuse a malformed sender with a vague "Invalid from".
        Say what's expected instead, before anything is sent."""
        value = value.strip()
        if not SENDER.fullmatch(value):
            raise ValueError(
                "SMTP_FROM must be an address, or a name and an address in angle "
                "brackets, with no quotes: PulseCheck <you@example.com>"
            )
        return value

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
