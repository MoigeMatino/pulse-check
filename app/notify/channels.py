"""Sending: email over SMTP, Slack through an incoming webhook.

Both raise on failure; the notifier task records the error and retries.
"""

import smtplib
from email.message import EmailMessage
from urllib.parse import urlsplit

import httpx

from app.dependencies.settings import get_settings

SEND_TIMEOUT_SECONDS = 10
SLACK_HOST = "hooks.slack.com"


class NotConfigured(Exception):
    """The channel can't be used on this server or for this user."""


def send_email(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.smtp_host:
        raise NotConfigured("Email isn't set up on this server (SMTP_HOST is empty)")
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(
        settings.smtp_host, settings.smtp_port, timeout=SEND_TIMEOUT_SECONDS
    ) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password or "")
        smtp.send_message(message)


def is_slack_webhook(url: str) -> bool:
    """Only Slack's own webhook host: the server must not post anywhere else."""
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname == SLACK_HOST


def send_slack(webhook_url: str | None, subject: str, body: str) -> None:
    if not webhook_url or not is_slack_webhook(webhook_url):
        raise NotConfigured("No valid Slack webhook is set for this account")
    text = f"*{subject}*\n{body}"
    response = httpx.post(
        webhook_url, json={"text": text}, timeout=SEND_TIMEOUT_SECONDS
    )
    response.raise_for_status()
