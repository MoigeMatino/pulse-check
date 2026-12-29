"""Tests for the Celery tasks, called directly (no broker, no worker).

Celery passes arguments as JSON, so ids arrive as strings; the tests do the same.

Tests marked xfail(strict=True) describe a known bug (see docs/build-log/01).
When the bug is fixed the test passes, strict mode turns that into a failure,
and the marker must be removed: the list of known bugs cannot go stale.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from sqlmodel import Session, select

import app.tasks.ssl_checker  # noqa: F401  (registers the tasks with Celery)
import app.tasks.uptime_monitor  # noqa: F401
from app.api.v1.models import AdHocSSLLog, SSLLog, UptimeLog, User, Website
from app.core.worker import celery_app
from app.exceptions.ssl import InvalidURLException
from app.tasks.ssl_checker import check_ssl_status_task
from app.tasks.uptime_monitor import check_website_uptime


@pytest.fixture
def website(test_db: Session) -> Website:
    user = User(id=uuid4(), email=f"owner-{uuid4()}@example.com", password_hash="x")
    site = Website(
        id=uuid4(), user_id=user.id, name="Example", url="https://example.com"
    )
    test_db.add_all([user, site])
    test_db.commit()
    return site


@contextmanager
def certificate(days_left: int = 90, issuer: str = "Test CA"):
    """Stand in for the TLS handshake: no network, a certificate we choose."""
    cert = MagicMock()
    cert.not_valid_after = datetime.now() + timedelta(days=days_left)
    cert.issuer.get_attributes_for_oid.return_value = [MagicMock(value=issuer)]
    with patch("app.tasks.ssl_checker.socket.create_connection"), patch(
        "app.tasks.ssl_checker.ssl.create_default_context"
    ), patch("app.tasks.ssl_checker.x509.load_der_x509_certificate", return_value=cert):
        yield


@contextmanager
def http_answer(status_code: int):
    """Stand in for the website: every request gets this status code."""
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        # A streamed body, so the client reads it and records .elapsed.
        return httpx.Response(status_code, stream=httpx.ByteStream(b"ok"))

    real_client = httpx.Client

    def client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)

    with patch("app.tasks.uptime_monitor.httpx.Client", side_effect=client):
        yield seen


# --- SSL checks --------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="bug: db.add(adhoc_ssl_log) runs for stored websites too, so the "
    "check fails with UnboundLocalError and is logged as invalid",
)
def test_ssl_check_of_a_stored_website_is_logged_as_valid(test_db, website):
    with certificate(days_left=90, issuer="Test CA"):
        result = check_ssl_status_task.run(website.url, str(website.id))

    assert result["valid"] is True
    assert result["issuer"] == "Test CA"
    log = test_db.exec(select(SSLLog).where(SSLLog.website_id == website.id)).one()
    assert log.is_valid is True


def test_failed_ssl_check_of_a_stored_website_is_logged_as_invalid(test_db, website):
    with patch(
        "app.tasks.ssl_checker.validate_url",
        side_effect=InvalidURLException("Invalid URL format"),
    ):
        result = check_ssl_status_task.run(website.url, str(website.id))

    assert result["valid"] is False
    assert result["error"] == "Invalid URL format"
    log = test_db.exec(select(SSLLog).where(SSLLog.website_id == website.id)).one()
    assert log.is_valid is False
    assert log.error == "Invalid URL format"


@pytest.mark.xfail(
    strict=True,
    reason="bug: db.commit() runs after the session has closed, so the "
    "one-off check is never saved",
)
def test_one_off_ssl_check_is_saved(test_db):
    with certificate():
        result = check_ssl_status_task.run("https://example.com")

    assert result["valid"] is True
    assert test_db.exec(select(AdHocSSLLog)).one().is_valid is True


@pytest.mark.xfail(
    strict=True, reason="bug: the error path builds the one-off log but never adds it"
)
def test_failed_one_off_ssl_check_is_saved(test_db):
    with patch(
        "app.tasks.ssl_checker.validate_url",
        side_effect=InvalidURLException("Invalid URL format"),
    ):
        check_ssl_status_task.run("https://example.com")

    assert test_db.exec(select(AdHocSSLLog)).one().is_valid is False


# --- Uptime checks -----------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="bug: the task requests the bare host name (example.com) with no "
    "scheme, httpx rejects it, and every HTTP check is recorded as down",
)
def test_website_answering_200_is_up(test_db, website):
    with http_answer(200) as requests:
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert requests and str(requests[0].url).startswith("https://example.com")
    assert result["is_up"] is True
    log = test_db.exec(select(UptimeLog)).one()
    assert log.is_up is True
    assert log.status_code == 200


@pytest.mark.xfail(
    strict=True,
    reason="bug: error_message is never set on the HTTP path, so a non-200 "
    "answer raises UnboundLocalError instead of being logged as down",
)
def test_website_answering_503_is_down(test_db, website):
    with http_answer(503), patch(
        "app.tasks.uptime_monitor.validate_url", return_value="https://example.com"
    ):
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert result["is_up"] is False
    log = test_db.exec(select(UptimeLog)).one()
    assert log.is_up is False
    assert log.status_code == 503


def test_invalid_website_id_is_rejected_without_a_check(test_db):
    with http_answer(200) as requests:
        result = check_website_uptime.run("https://example.com", "not-a-uuid", "http")

    assert result == {"website_id": "not-a-uuid", "error": "Invalid website_id"}
    assert requests == []


def test_unknown_check_type_is_rejected(test_db, website):
    result = check_website_uptime.run(website.url, str(website.id), "dns")

    assert result["error"] == "Invalid check_type"


# --- Scheduling --------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="bug: the beat schedule names app.tasks.uptime_checker, but the "
    "module is uptime_monitor, so uptime checks are never scheduled",
)
def test_every_scheduled_task_exists():
    missing = [
        entry["task"]
        for entry in celery_app.conf.beat_schedule.values()
        if entry["task"] not in celery_app.tasks
    ]
    assert missing == []
