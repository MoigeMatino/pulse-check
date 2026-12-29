"""When to send what, to whom. Sending itself is app/tasks/notifier.py.

Rules (decision 015):
- A downtime incident alerts once it has lasted the user's threshold
  (default 5 minutes), judged at each check, so it takes effect at the first
  check after it. A threshold of 0 alerts on the first failed check.
- "Back up" goes out when the incident is resolved (the site stayed up for
  the flapping window), and only if the "down" alert went out.
- An invalid certificate alerts at once (it is checked daily); "valid again"
  follows only if that alert went out.
- An expiring certificate gets reminders at the website's warning threshold
  (30 days by default), 7 days and 1 day: only the nearest mark that has been
  reached, so a first check at 5 days left doesn't send the 30-day one too.

Every message has a dedupe_key, unique in the database, so nothing is queued
twice: not by retries, a flapping site, or a check that runs again.
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlmodel import Session, select

from app.api.v1.models import Incident, IncidentKind, Notification, User, Website
from app.incidents import state_of
from app.notify import messages
from app.notify.preferences import channel_settings
from app.utils.generic import as_utc

REMINDER_DAYS = (7, 1)  # plus each website's warning_threshold_days


def _already(db: Session, key: str) -> Optional[Notification]:
    return db.exec(select(Notification).where(Notification.dedupe_key == key)).first()


def _queue(
    db: Session,
    user: User,
    website: Website,
    channel: str,
    kind: str,
    key: str,
    message: tuple[str, str],
    incident: Optional[Incident] = None,
) -> Optional[Notification]:
    if _already(db, key):
        return None
    subject, body = message
    notification = Notification(
        user_id=user.id,
        website_id=website.id,
        incident_id=incident.id if incident else None,
        channel=channel,
        kind=kind,
        dedupe_key=key,
        subject=subject,
        body=body,
    )
    db.add(notification)
    return notification


def _went_out(db: Session, key: str) -> bool:
    earlier = _already(db, key)
    return earlier is not None and earlier.status != "failed"


def alerts_for_incident(
    db: Session, incident: Incident, now: datetime
) -> list[Notification]:
    """Queue whatever this incident calls for now. The incident must have an
    id (flush first); the caller commits and then dispatches."""
    website = db.get(Website, incident.website_id)
    user = db.get(User, website.user_id)
    state = state_of(incident)
    queued = []
    for setting in channel_settings(db, user):
        if not setting.enabled:
            continue
        key = f"incident:{incident.id}:{setting.channel}"

        def queue(kind, message):
            queued.append(
                _queue(
                    db,
                    user,
                    website,
                    setting.channel,
                    kind,
                    f"{key}:{kind}",
                    message,
                    incident,
                )
            )

        if incident.kind == IncidentKind.DOWN:
            lasted = as_utc(now) - as_utc(incident.started_at)
            threshold = timedelta(minutes=setting.threshold_minutes)
            if state == "open" and lasted >= threshold:
                queue("down", messages.down(website, incident, now))
            elif (
                state == "resolved"
                and incident.recovered_at is not None  # not ended by stopped checks
                and _went_out(db, f"{key}:down")
            ):
                queue("back_up", messages.back_up(website, incident))
        else:
            if state != "resolved":
                queue("ssl_invalid", messages.ssl_invalid(website, incident))
            elif incident.recovered_at is not None and _went_out(
                db, f"{key}:ssl_invalid"
            ):
                queue("ssl_fixed", messages.ssl_fixed(website))
    return [n for n in queued if n is not None]


def expiry_reminders(
    db: Session,
    website: Website,
    expires: datetime,
    issuer: Optional[str],
    now: datetime,
) -> list[Notification]:
    """Queue the reminder for the nearest mark reached, once per certificate
    (a renewed certificate has a new expiry date, so its reminders start over)."""
    days_left = (as_utc(expires) - as_utc(now)).days
    marks = {website.warning_threshold_days, *REMINDER_DAYS}
    reached = [mark for mark in marks if days_left <= mark]
    if not reached or days_left < 0:
        return []
    mark = min(reached)
    user = db.get(User, website.user_id)
    queued = []
    for setting in channel_settings(db, user):
        if not setting.enabled:
            continue
        key = (
            f"expiry:{website.id}:{as_utc(expires).date().isoformat()}"
            f":{mark}:{setting.channel}"
        )
        message = messages.ssl_expiring(website, expires, days_left, issuer)
        queued.append(
            _queue(db, user, website, setting.channel, "ssl_expiring", key, message)
        )
    return [n for n in queued if n is not None]
