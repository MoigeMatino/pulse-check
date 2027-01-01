"""Tests for the Celery tasks, called directly (no broker, no worker).

Celery passes arguments as JSON, so ids arrive as strings; the tests do the same.
No test reaches a real website: the TLS handshake, HTTP and ping are replaced.

A test marked xfail(strict=True) describes a known bug. When the bug is fixed
the test passes, strict mode fails the run, and the marker must come off.
"""

import inspect
import ssl
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from sqlmodel import Session, select

import app.tasks.ssl_checker  # noqa: F401  (registers the tasks with Celery)
import app.tasks.uptime_monitor  # noqa: F401
from app.api.v1.models import AdHocSSLLog, CheckType, SSLLog, UptimeLog, User, Website
from app.api.v1.routes.ssl import check_ssl
from app.exceptions.ssl import InvalidURLException
from app.tasks.ssl_checker import SSL_TIMEOUT_SECONDS, check_ssl_status_task
from app.tasks.uptime_monitor import check_website_uptime, schedule_uptime_checks
from tests.certificates import make_certificate
from tests.conftest import PUBLIC_ADDRESS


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
    """Stand in for the TLS handshake: no network, a real certificate we choose."""
    # Issued a minute ago, so it has days_left whole days (and a little) to run.
    issued = datetime.now(timezone.utc) - timedelta(minutes=1)
    cert = make_certificate(issuer=issuer, issued=issued, days=days_left)
    with patch("app.tasks.ssl_checker.socket.create_connection") as connect, patch(
        "app.tasks.ssl_checker.ssl.create_default_context"
    ) as context, patch(
        "app.tasks.ssl_checker.x509.load_der_x509_certificate", return_value=cert
    ):
        tls = context.return_value.wrap_socket.return_value.__enter__.return_value
        tls.version.return_value = "TLSv1.3"
        yield connect


@contextmanager
def website_answering(handler):
    """Stand in for the website: handler(request) returns each answer."""
    seen = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    real_client = httpx.Client

    def client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(record), **kwargs)

    with patch("app.tasks.uptime_monitor.httpx.Client", side_effect=client):
        yield seen


def answer(status_code: int, **kwargs) -> httpx.Response:
    # A streamed body, so the client reads it and records .elapsed.
    return httpx.Response(status_code, stream=httpx.ByteStream(b"ok"), **kwargs)


@contextmanager
def http_answer(status_code: int):
    """Every request gets this status code."""
    with website_answering(lambda request: answer(status_code)) as seen:
        yield seen


@contextmanager
def retry_number(task, retries: int):
    """Run the task as if Celery were on this retry."""
    task.push_request(retries=retries)
    try:
        yield
    finally:
        task.pop_request()


def only_log(test_db: Session) -> UptimeLog:
    return test_db.exec(select(UptimeLog)).one()


# --- SSL checks --------------------------------------------------------------


def test_ssl_check_of_a_stored_website_is_logged_as_valid(test_db, website):
    with certificate(days_left=90, issuer="Test CA"):
        result = check_ssl_status_task.run(website.url, str(website.id))

    assert result["valid"] is True
    assert result["issuer"] == "Test CA"
    assert result["days_remaining"] in (89, 90)
    assert result["needs_renewal"] is False
    log = test_db.exec(select(SSLLog).where(SSLLog.website_id == website.id)).one()
    assert log.is_valid is True
    assert log.issuer == "Test CA"


def test_ssl_check_updates_the_website(test_db, website):
    with certificate(days_left=10):
        check_ssl_status_task.run(website.url, str(website.id))

    test_db.refresh(website)
    assert website.ssl_last_checked is not None
    expiry = website.ssl_expiry_date.replace(tzinfo=timezone.utc)
    assert expiry - datetime.now(timezone.utc) > timedelta(days=9)


def test_certificate_expiring_soon_needs_renewal(test_db, website):
    with certificate(days_left=10):
        result = check_ssl_status_task.run(website.url, str(website.id))

    assert result["needs_renewal"] is True


def test_ssl_check_has_a_timeout(test_db, website):
    with certificate() as connect:
        check_ssl_status_task.run(website.url, str(website.id))

    # It connects to the vetted address, not the name (see app/utils/network.py).
    connect.assert_called_once_with((PUBLIC_ADDRESS, 443), timeout=SSL_TIMEOUT_SECONDS)


def test_untrusted_certificate_is_logged_as_invalid(test_db, website):
    refused = ssl.SSLCertVerificationError("certificate has expired")
    with patch("app.tasks.ssl_checker.socket.create_connection", side_effect=refused):
        result = check_ssl_status_task.run(website.url, str(website.id))

    assert result["valid"] is False
    assert "certificate has expired" in result["error"]
    log = test_db.exec(select(SSLLog).where(SSLLog.website_id == website.id)).one()
    assert log.is_valid is False
    assert "certificate has expired" in log.error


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


def test_one_off_ssl_check_is_saved(test_db):
    with certificate():
        result = check_ssl_status_task.run("https://example.com")

    assert result["valid"] is True
    assert test_db.exec(select(AdHocSSLLog)).one().is_valid is True


def test_failed_one_off_ssl_check_is_saved(test_db):
    with patch(
        "app.tasks.ssl_checker.validate_url",
        side_effect=InvalidURLException("Invalid URL format"),
    ):
        check_ssl_status_task.run("https://example.com")

    assert test_db.exec(select(AdHocSSLLog)).one().is_valid is False


def test_one_off_ssl_endpoint_does_not_block_the_event_loop():
    # FastAPI runs a plain def in a worker thread; an async def that blocks on
    # the network would stall every other request while it waits.
    assert not inspect.iscoroutinefunction(check_ssl)


# --- Uptime checks: HTTP -----------------------------------------------------


def test_website_answering_200_is_up(test_db, website):
    with http_answer(200) as requests:
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert str(requests[0].url) == "https://example.com"
    assert result["is_up"] is True
    log = only_log(test_db)
    assert log.is_up is True
    assert log.status_code == 200
    assert log.error_message is None


def test_website_answering_503_is_down(test_db, website):
    with http_answer(503):
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert result["is_up"] is False
    log = only_log(test_db)
    assert log.is_up is False
    assert log.status_code == 503
    assert log.error_message == "Answered with HTTP 503"


def test_website_answering_404_is_down(test_db, website):
    with http_answer(404):
        check_website_uptime.run(website.url, str(website.id), "http")

    assert only_log(test_db).is_up is False


def test_redirects_are_followed(test_db, website):
    def handler(request):
        if request.url.path == "/":
            return answer(301, headers={"Location": "https://example.com/home"})
        return answer(200)

    with website_answering(handler) as requests:
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert [r.url.path for r in requests] == ["/", "/home"]
    assert result["is_up"] is True
    assert only_log(test_db).status_code == 200


def test_every_check_names_itself_redirects_included(test_db, website):
    def handler(request):
        if request.url.path == "/":
            return answer(301, headers={"Location": "https://example.com/home"})
        return answer(200)

    with website_answering(handler) as requests:
        check_website_uptime.run(website.url, str(website.id), "http")

    agents = [r.headers["User-Agent"] for r in requests]
    assert len(agents) == 2
    assert all(a.startswith("PulseCheck/1.0 (") for a in agents)
    assert all("+https://github.com/MoigeMatino/pulse-check" in a for a in agents)


def test_response_time_is_in_milliseconds(test_db, website):
    def slow(request):
        time.sleep(0.05)
        return answer(200)

    with website_answering(slow):
        check_website_uptime.run(website.url, str(website.id), "http")

    # 50 ms, not 0.05 seconds rounded to 0.
    assert 50 <= only_log(test_db).response_time < 1000


def test_connection_error_is_down(test_db, website):
    def refuse(request):
        raise httpx.ConnectError("Connection refused")

    with website_answering(refuse):
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert result["is_up"] is False
    assert only_log(test_db).error_message == "Connection refused"


def test_timeout_is_retried_before_recording_down(test_db, website):
    def hang(request):
        raise httpx.ReadTimeout("timed out")

    # Called directly, Celery's retry re-raises the error instead of queueing.
    with website_answering(hang), pytest.raises(httpx.ReadTimeout):
        check_website_uptime.run(website.url, str(website.id), "http")
    assert test_db.exec(select(UptimeLog)).all() == []


def test_timeout_on_the_last_retry_is_recorded_as_down(test_db, website):
    def hang(request):
        raise httpx.ReadTimeout("timed out")

    with website_answering(hang), retry_number(check_website_uptime, 3):
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert result["is_up"] is False
    assert only_log(test_db).error_message == "No answer within 10 seconds"


def test_invalid_website_id_is_rejected_without_a_check(test_db):
    with http_answer(200) as requests:
        result = check_website_uptime.run("https://example.com", "not-a-uuid", "http")

    assert result == {"website_id": "not-a-uuid", "error": "Invalid website_id"}
    assert requests == []


def test_unknown_check_type_is_rejected(test_db, website):
    result = check_website_uptime.run(website.url, str(website.id), "dns")

    assert result["error"] == "Invalid check_type"


# --- Uptime checks: ping -----------------------------------------------------


def test_ping_answered_is_up_in_milliseconds(test_db, website):
    with patch("app.tasks.uptime_monitor.ping", return_value=0.023) as ping:
        result = check_website_uptime.run(website.url, str(website.id), "ping")

    assert ping.call_args.args[0] == PUBLIC_ADDRESS
    assert result["is_up"] is True
    assert only_log(test_db).response_time == 23


def test_ping_without_answer_is_down(test_db, website):
    with patch("app.tasks.uptime_monitor.ping", return_value=None):
        check_website_uptime.run(website.url, str(website.id), "ping")

    log = only_log(test_db)
    assert log.is_up is False
    assert log.error_message == "No answer to ping within 10 seconds"


def test_ping_not_permitted_on_this_server_records_nothing(test_db, website):
    with patch("app.tasks.uptime_monitor.ping", side_effect=PermissionError()):
        result = check_website_uptime.run(website.url, str(website.id), "ping")

    assert result["error"] == "Ping is not available"
    assert test_db.exec(select(UptimeLog)).all() == []


# --- Scheduling --------------------------------------------------------------


def test_every_scheduled_task_exists_in_a_fresh_worker():
    # A fresh interpreter loads tasks the way a worker does (from `include`),
    # so tasks imported by this test module cannot hide a missing one.
    code = (
        "from app.core.worker import celery_app as app\n"
        "app.loader.import_default_modules()\n"
        "print([e['task'] for e in app.conf.beat_schedule.values()"
        " if e['task'] not in app.tasks])\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"


def test_due_websites_are_queued_for_a_check(test_db, website):
    website.check_type = CheckType.PING
    recent = Website(
        id=uuid4(),
        user_id=website.user_id,
        name="Checked a minute ago",
        url="https://recent.example.com",
        uptime_last_checked=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    test_db.add_all([website, recent])
    test_db.commit()

    with patch.object(check_website_uptime, "delay") as delay:
        queued = schedule_uptime_checks.run()

    assert queued == 1
    delay.assert_called_once_with(website.url, str(website.id), "ping")
    test_db.refresh(website)
    assert website.uptime_last_checked is not None
