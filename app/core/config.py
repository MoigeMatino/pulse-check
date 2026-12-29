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

    # Read from the repository root; Docker Compose passes the same values as
    # environment variables, which take precedence.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
