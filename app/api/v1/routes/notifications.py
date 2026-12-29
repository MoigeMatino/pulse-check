from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from app.api.v1.models import NotificationPreference, NotificationType, User
from app.api.v1.schemas import (
    ChannelPreference,
    NotificationPreferencesRead,
    NotificationPreferencesUpdate,
)
from app.auth import get_current_user
from app.dependencies.db import get_db
from app.notify.preferences import CHANNELS, DEFAULT_THRESHOLD_MINUTES

router = APIRouter(prefix="/notification-preferences", tags=["notifications"])


def _row(db: Session, user: User, channel: NotificationType):
    return db.exec(
        select(NotificationPreference).where(
            NotificationPreference.user_id == user.id,
            NotificationPreference.notification_type == channel,
        )
    ).first()


def _read(db: Session, user: User) -> NotificationPreferencesRead:
    """What the user chose, before Slack's "needs a webhook" rule: the
    dashboard shows the switch and, separately, whether a webhook is set."""
    chosen = {}
    for channel in CHANNELS:
        row = _row(db, user, channel)
        chosen[channel.value] = ChannelPreference(
            enabled=row.is_enabled if row else True,
            threshold_minutes=(
                row.threshold_minutes if row else DEFAULT_THRESHOLD_MINUTES
            ),
        )
    return NotificationPreferencesRead(
        **chosen, slack_webhook_set=bool(user.slack_webhook)
    )


@router.get("", response_model=NotificationPreferencesRead)
def get_preferences(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> NotificationPreferencesRead:
    """Which channels alert you, and after how many minutes of downtime."""
    return _read(db, current_user)


@router.put("", response_model=NotificationPreferencesRead)
def update_preferences(
    update: NotificationPreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> NotificationPreferencesRead:
    """Change any of: email or Slack on or off, and each one's threshold."""
    for channel in CHANNELS:
        change = getattr(update, channel.value)
        if change is None:
            continue
        row = _row(db, current_user, channel) or NotificationPreference(
            user_id=current_user.id, notification_type=channel
        )
        if change.enabled is not None:
            row.is_enabled = change.enabled
        if change.threshold_minutes is not None:
            row.threshold_minutes = change.threshold_minutes
        db.add(row)
    db.commit()
    return _read(db, current_user)
