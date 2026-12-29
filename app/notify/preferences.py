"""Which channels a user wants, and after how long. No row means the default."""

from dataclasses import dataclass

from sqlmodel import Session, select

from app.api.v1.models import NotificationPreference, NotificationType, User

DEFAULT_THRESHOLD_MINUTES = 5
CHANNELS = (NotificationType.EMAIL, NotificationType.SLACK)  # SMS comes later


@dataclass
class ChannelSetting:
    channel: str
    enabled: bool
    threshold_minutes: int


def channel_settings(db: Session, user: User) -> list[ChannelSetting]:
    """Email is on unless switched off. Slack is on once a webhook is set,
    unless switched off."""
    rows = {
        row.notification_type: row
        for row in db.exec(
            select(NotificationPreference).where(
                NotificationPreference.user_id == user.id
            )
        ).all()
    }
    settings = []
    for channel in CHANNELS:
        row = rows.get(channel)
        enabled = row.is_enabled if row else True
        if channel == NotificationType.SLACK and not user.slack_webhook:
            enabled = False
        threshold = row.threshold_minutes if row else DEFAULT_THRESHOLD_MINUTES
        settings.append(ChannelSetting(channel.value, enabled, threshold))
    return settings
