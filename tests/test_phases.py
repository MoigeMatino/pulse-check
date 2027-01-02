"""Where each check's time goes (#203): connecting, the secure handshake,
waiting for the server, downloading.

PhaseTimer is fed httpcore's trace steps on a clock the test controls. The
stand-in website is a real HTTP server on this machine, so the phases come
from a real request; no test reaches a real website.
"""

import http.server
import threading
import time
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlmodel import Session, select

from app.api.v1.models import UptimeLog, User, Website
from app.tasks.uptime_monitor import PhaseTimer, check_http, check_website_uptime


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def feed(timer: PhaseTimer, clock: Clock, steps: list[tuple[str, float]]):
    """Each step is (trace name, milliseconds it takes)."""
    for name, took in steps:
        timer(f"{name}.started", {})
        clock.now += took
        timer(f"{name}.complete", {})


ONE_REQUEST = [
    ("connection.connect_tcp", 30),
    ("connection.start_tls", 45),
    ("http11.send_request_headers", 1),
    ("http11.send_request_body", 1),
    ("http11.receive_response_headers", 118),
    ("http11.receive_response_body", 12),
]


def test_each_phase_is_the_time_its_steps_took():
    clock = Clock()
    timer = PhaseTimer(clock)
    feed(timer, clock, ONE_REQUEST)
    assert timer.phases(secure=True) == {
        "connect_ms": 30,
        "tls_ms": 45,
        "wait_ms": 120,  # sending the request and waiting for the answer to start
        "download_ms": 12,
    }


def test_after_a_redirect_only_the_final_request_counts():
    clock = Clock()
    timer = PhaseTimer(clock)
    redirect = [
        ("connection.connect_tcp", 500),
        ("http11.send_request_headers", 1),
        ("http11.receive_response_headers", 700),
        ("http11.receive_response_body", 1),
    ]
    feed(timer, clock, redirect + ONE_REQUEST)
    assert timer.phases(secure=True)["wait_ms"] == 120
    assert timer.phases(secure=True)["connect_ms"] == 30


def test_a_reused_connection_spends_nothing_connecting():
    clock = Clock()
    timer = PhaseTimer(clock)
    feed(timer, clock, ONE_REQUEST[2:])
    assert timer.phases(secure=True) == {
        "connect_ms": 0,
        "tls_ms": 0,
        "wait_ms": 120,
        "download_ms": 12,
    }


def test_plain_http_has_no_handshake_not_a_zero_one():
    clock = Clock()
    timer = PhaseTimer(clock)
    feed(timer, clock, [ONE_REQUEST[0], *ONE_REQUEST[2:]])
    assert timer.phases(secure=False)["tls_ms"] is None


def test_no_answer_means_no_phases():
    clock = Clock()
    timer = PhaseTimer(clock)
    feed(timer, clock, ONE_REQUEST[:3])  # the answer never came
    assert timer.phases(secure=True) == dict.fromkeys(
        ("connect_ms", "tls_ms", "wait_ms", "download_ms")
    )


# --- A real request to a stand-in website on this machine --------------------

SERVER_THINKS_S = 0.08


@contextmanager
def slow_website():
    """Answers after SERVER_THINKS_S; /moved redirects to /."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/moved":
                self.send_response(302)
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            time.sleep(SERVER_THINKS_S)
            body = b"hello" * 1000
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def test_a_check_measures_where_its_time_went():
    with slow_website() as url:
        result = check_http(url + "/moved")
    assert result["is_up"] is True
    # The server's thinking shows up as waiting, not connecting or downloading.
    assert result["wait_ms"] >= SERVER_THINKS_S * 1000 - 5
    assert result["connect_ms"] is not None and result["connect_ms"] < 50
    assert result["download_ms"] is not None
    assert result["tls_ms"] is None  # plain http
    # The phases fit inside the check's total time.
    assert result["connect_ms"] + result["wait_ms"] + result["download_ms"] <= (
        result["response_time"] + 2
    )


@pytest.fixture
def website(test_db: Session) -> Website:
    user = User(id=uuid4(), email=f"owner-{uuid4()}@example.com", password_hash="x")
    site = Website(id=uuid4(), user_id=user.id, name="Slow", url="https://x.example")
    test_db.add_all([user, site])
    test_db.commit()
    return site


def test_each_check_stores_its_phases(test_db, website):
    # The stand-in's address has no TLD, which the task's URL check refuses;
    # that check has its own tests.
    with slow_website() as url, patch("app.tasks.uptime_monitor.validate_url"):
        check_website_uptime.run(url, str(website.id))
    log = test_db.exec(select(UptimeLog)).one()
    assert log.is_up, log.error_message
    assert log.wait_ms >= SERVER_THINKS_S * 1000 - 5
    assert log.connect_ms is not None and log.download_ms is not None
    assert log.tls_ms is None
