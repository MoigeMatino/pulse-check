from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    postgres_db: str
    postgres_user: str
    postgres_password: str
    db_host: str
    db_port: str
    secret_key: str
    encryption_algo: str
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

    # The AI incident explainer (app/explainer). Without a key it is off:
    # nothing is sent anywhere and incidents simply have no explanation.
    anthropic_api_key: str | None = None
    explainer_model: str = "claude-haiku-5-5"
    explainer_effort: str = "medium"

    # Read from the repository root; Docker Compose passes the same values as
    # environment variables, which take precedence.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
