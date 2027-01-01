"""Forgot password: email a single-use link, then set a new password from it.

The rules, and why:
- Asking for a link answers the same whether or not the email has an account,
  and all the work (the lookup, the limit, the email) happens after the answer
  has gone, so neither the words nor the timing say who has an account.
- The token is random, lasts 30 minutes, works once, and only its SHA-256 is
  stored: a copy of the database can't be used to reset anyone's password.
- The link is built from settings, never from the request's Host header (a
  caller could otherwise make PulseCheck email a link to their own server).
- The token sits in the URL fragment (#reset=...), which browsers don't send
  to servers, so it stays out of access logs.
- At most 3 emails per account per hour, counted here because the Redis rate
  limiter is off on the free host.
"""

import hashlib
import logging
import secrets
import smtplib
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func
from sqlmodel import Session, select

from app.api.v1.models import PasswordReset, RefreshToken, User
from app.auth import get_password_hash
from app.dependencies.db import SessionLocal
from app.dependencies.settings import get_settings
from app.notify.channels import send_email
from app.utils.generic import as_utc

logger = logging.getLogger(__name__)

LIFETIME = timedelta(minutes=30)
PER_HOUR = 3
ANSWER = (
    "If that email has a PulseCheck account, a link to choose a new password "
    "is on its way. It works once, for 30 minutes."
)
SPENT = "This link has expired or was already used. Ask for a new one."


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def app_url() -> str | None:
    settings = get_settings()
    url = settings.app_url or settings.render_external_url
    return url.rstrip("/") if url else None


def user_by_email(db: Session, email: str) -> User | None:
    wanted = email.strip().lower()
    return db.exec(select(User).where(func.lower(User.email) == wanted)).first()


def start(
    db: Session, email: str, now: datetime | None = None
) -> tuple[str, str] | None:
    """Make a reset link for this email's account. Returns (address, link) to
    email, or None when nothing should be sent: no such account, too many
    links this hour, or no app address to link to."""
    now = now or datetime.now(timezone.utc)
    user = user_by_email(db, email)
    if user is None:
        return None
    base = app_url()
    if base is None:
        logger.error("Password reset asked for, but APP_URL isn't set: no email sent")
        return None
    recent = db.exec(
        select(func.count())
        .select_from(PasswordReset)
        .where(PasswordReset.user_id == user.id)
        .where(PasswordReset.created_at > now - timedelta(hours=1))
    ).one()
    if recent >= PER_HOUR:
        logger.warning("Password reset limit reached for user %s", user.id)
        return None
    token = secrets.token_urlsafe(32)
    db.add(
        PasswordReset(
            user_id=user.id,
            token_hash=token_hash(token),
            created_at=now,
            expires_at=now + LIFETIME,
        )
    )
    db.commit()
    return user.email, f"{base}/#reset={token}"


def message(link: str) -> tuple[str, str]:
    subject = "Choose a new PulseCheck password"
    body = (
        "Someone, hopefully you, asked to reset the password of the PulseCheck "
        "account for this email.\n\n"
        f"Choose a new password here (the link works once, for 30 minutes):\n{link}\n\n"
        "If it wasn't you, ignore this email: your password stays as it is.\n"
    )
    return subject, body


def why(error: Exception) -> str:
    """A failure in words fit for the logs: the mail server's code and reason,
    never the recipient's address (some errors carry it) or the link."""
    name = type(error).__name__
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return name  # its text holds the address
    if isinstance(error, smtplib.SMTPResponseException):
        reason = error.smtp_error
        if isinstance(reason, bytes):
            reason = reason.decode(errors="replace")
        return f"{name}: {error.smtp_code} {' '.join(str(reason).split())[:200]}"
    return f"{name}: {' '.join(str(error).split())[:200]}"


def send(address: str, link: str) -> None:
    """Runs after the answer has gone out. The outcome is logged, never shown:
    showing it would say the account exists. Neither the address nor the link
    is logged."""
    try:
        send_email(address, *message(link))
    except Exception as error:  # noqa: BLE001 - any failure is only logged
        logger.error("Password reset email failed: %s", why(error))
    else:
        logger.info("Password reset email accepted by the mail server")


def handle_request(email: str) -> None:
    """Everything a reset request does, run after the answer: its own session,
    since the request's is closed by then."""
    with SessionLocal() as db:
        made = start(db, email)
    if made:
        send(*made)


class Spent(Exception):
    """The token is unknown, used or expired."""


def finish(db: Session, token: str, password: str, now: datetime | None = None) -> None:
    """Set the new password from a link: once, in time. Ends every session and
    cancels the account's other links."""
    now = now or datetime.now(timezone.utc)
    reset = db.exec(
        select(PasswordReset).where(PasswordReset.token_hash == token_hash(token))
    ).first()
    if reset is None or reset.used_at is not None or as_utc(reset.expires_at) <= now:
        raise Spent(SPENT)
    user = db.get(User, reset.user_id)
    user.password_hash = get_password_hash(password)
    others = select(PasswordReset).where(
        PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)
    )
    for link in db.exec(others).all():
        link.used_at = now
        db.add(link)
    db.add(user)
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.commit()
