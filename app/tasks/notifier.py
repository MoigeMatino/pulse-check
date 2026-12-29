import logging
import random
from datetime import datetime, timedelta, timezone

from sqlmodel import select

from app.api.v1.models import Notification, User
from app.core.worker import celery_app
from app.dependencies.db import SessionLocal
from app.notify.channels import NotConfigured, send_email, send_slack

logger = logging.getLogger(__name__)

BASE_RETRY_DELAY = 30
STUCK_AFTER = timedelta(minutes=5)


@celery_app.task(bind=True, max_retries=5)
def send_notification(self, notification_id: int) -> str:
    """Send one queued notification, retrying with backoff if the provider
    fails. A notification already sent is never sent again."""
    with SessionLocal() as db:
        notification = db.get(Notification, notification_id)
        if notification is None:
            return "missing"
        if notification.status == "sent":
            return "sent"
        user = db.get(User, notification.user_id)
        notification.attempts += 1
        try:
            if notification.channel == "email":
                send_email(user.email, notification.subject, notification.body)
            elif notification.channel == "slack":
                send_slack(user.slack_webhook, notification.subject, notification.body)
            else:
                raise NotConfigured(f"Unknown channel {notification.channel}")
        except NotConfigured as e:
            # Retrying won't help: the server or the account isn't set up.
            notification.status, notification.error = "failed", str(e)
        except Exception as e:
            notification.error = str(e) or type(e).__name__
            if self.request.retries < self.max_retries:
                db.add(notification)
                db.commit()
                delay = random.uniform(
                    0, BASE_RETRY_DELAY * (2**self.request.retries)
                )
                logger.warning(f"Sending notification {notification_id} failed: {e}")
                raise self.retry(exc=e, countdown=delay)
            notification.status = "failed"
        else:
            notification.status = "sent"
            notification.sent_at = datetime.now(timezone.utc)
            notification.error = None
        db.add(notification)
        db.commit()
        return notification.status


def ids_of(notifications: list[Notification], db) -> list[int]:
    """Their ids, read before the commit: after it, the objects expire and
    can't be read once the session closes."""
    db.flush()
    return [n.id for n in notifications]


def dispatch(notification_ids: list[int]) -> None:
    """Queue sending. Call after the commit, so the worker finds the rows."""
    for notification_id in notification_ids:
        send_notification.delay(notification_id)


def stuck_notifications(db, now: datetime) -> list[int]:
    """Notifications saved but never handed to the queue: the process died
    between commit and dispatch, or Redis was down. The scheduler sends them.
    (Ones being retried have attempts > 0 and are left to their retry.)"""
    rows = db.exec(
        select(Notification.id).where(
            Notification.status == "pending",
            Notification.attempts == 0,
            Notification.created_at <= now - STUCK_AFTER,
        )
    ).all()
    return list(rows)
