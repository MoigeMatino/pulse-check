import logging
import smtplib

from app import password_reset
from app.dependencies.db import engine
from app.notify.channels import NotConfigured

ADDRESS = "owner@example.com"
LINK = "https://pulse.example/#reset=" + "t" * 43


def test_sql_is_not_printed_by_default():
    # Statements with their values would put emails and password hashes in the logs.
    assert engine.echo is False


def send_with(monkeypatch, caplog, outcome):
    def fake_send(to, subject, body):
        if outcome:
            raise outcome

    monkeypatch.setattr(password_reset, "send_email", fake_send)
    with caplog.at_level(logging.INFO, logger="app.password_reset"):
        password_reset.send(ADDRESS, LINK)
    return caplog.text


def test_a_sent_reset_email_is_logged_without_address_or_link(monkeypatch, caplog):
    text = send_with(monkeypatch, caplog, None)
    assert "Password reset email accepted by the mail server" in text
    assert ADDRESS not in text and "#reset=" not in text


def test_a_refusal_logs_the_servers_code_and_reason(monkeypatch, caplog):
    refused = smtplib.SMTPAuthenticationError(535, b"5.7.8 Authentication failed")
    text = send_with(monkeypatch, caplog, refused)
    expected = "SMTPAuthenticationError: 535 5.7.8 Authentication failed"
    assert f"Password reset email failed: {expected}" in text


def test_a_refused_recipient_never_logs_the_address(monkeypatch, caplog):
    refused = smtplib.SMTPRecipientsRefused(
        {ADDRESS: (550, b"no such user " + ADDRESS.encode())}
    )
    text = send_with(monkeypatch, caplog, refused)
    assert "failed: SMTPRecipientsRefused" in text and ADDRESS not in text


def test_other_failures_say_what_happened(monkeypatch, caplog):
    text = send_with(
        monkeypatch, caplog, NotConfigured("Email isn't set up on this server")
    )
    assert "failed: NotConfigured: Email isn't set up on this server" in text
    text = send_with(monkeypatch, caplog, TimeoutError("timed out"))
    assert "TimeoutError: timed out" in text
