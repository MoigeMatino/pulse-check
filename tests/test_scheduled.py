"""The route an outside scheduler calls to start the periodic jobs."""

import pytest

from app.api.v1.routes import scheduled
from app.dependencies.settings import get_settings


@pytest.fixture
def started(monkeypatch):
    """Record which jobs were started instead of running them."""
    calls = []
    for name in scheduled.JOBS:
        monkeypatch.setitem(
            scheduled.JOBS,
            name,
            type("Job", (), {"delay": lambda n=name: calls.append(n)}),
        )
    return calls


def test_the_route_is_off_without_a_token(client, monkeypatch, started):
    monkeypatch.setattr(get_settings(), "cron_token", None)
    response = client.post("internal/run", headers={"Authorization": "Bearer "})
    assert response.status_code == 404
    assert started == []


@pytest.mark.parametrize("header", [None, "Bearer wrong", "s3cret", "Bearer s3cret "])
def test_a_wrong_or_missing_token_is_refused(client, monkeypatch, started, header):
    monkeypatch.setattr(get_settings(), "cron_token", "s3cret")
    headers = {"Authorization": header} if header else {}
    response = client.post("internal/run", headers=headers)
    assert response.status_code == 401
    assert started == []


@pytest.mark.parametrize("job", ["checks", "ssl"])
def test_the_right_token_starts_the_job(client, monkeypatch, started, job):
    monkeypatch.setattr(get_settings(), "cron_token", "s3cret")
    response = client.post(
        f"internal/run?job={job}", headers={"Authorization": "Bearer s3cret"}
    )
    assert response.status_code == 202
    assert started == [job]


def test_an_unknown_job_is_refused(client, monkeypatch, started):
    monkeypatch.setattr(get_settings(), "cron_token", "s3cret")
    response = client.post(
        "internal/run?job=everything", headers={"Authorization": "Bearer s3cret"}
    )
    assert response.status_code == 422
    assert started == []


def test_a_database_url_wins_over_the_parts(monkeypatch):
    from app.core.config import Settings
    from app.dependencies.db import database_url

    url = "postgresql://u:p@ep-x.neon.tech/pulse?sslmode=require"
    settings = Settings(database_url=url, secret_key="x", encryption_algo="HS256")
    assert database_url(settings) == url
    for name in (
        "DATABASE_URL",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "DB_HOST",
        "DB_PORT",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        database_url(Settings(secret_key="x", encryption_algo="HS256", _env_file=None))
