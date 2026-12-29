"""Alerts: when they go out, when they don't, what they say, how they're sent.

The rules are in app/alerts.py (decision 015). Most tests drive incidents
with record_check, five minutes apart like the real schedule, then look at
the notifications queued. Nothing is sent for real: SMTP and Slack are fakes.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from sqlmodel import Session, select

from app.alerts import alerts_for_incident, expiry_reminders
from app.api.v1.models import (
    Incident,
    Notification,
    NotificationPreference,
    NotificationType,
    User,
    Website,
)
from app.dependencies.settings import get_settings
from app.incidents import FLAPPING_WINDOW, record_check
from app.notify import messages
from app.tasks.notifier import send_notification

START = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
FIVE = timedelta(minutes=5)
UP, DOWN = True, False
SLACK = "https://hooks.slack.com/services/T0/B0/abc"


@pytest.fixture
def user(test_db: Session) -> User:
    user = User(id=uuid4(), email="owner@example.com", password_hash="x")
    test_db.add(user)
    test_db.commit()
    return user


@pytest.fixture
def website(test_db: Session, user) -> Website:
    site = Website(id=uuid4(), user_id=user.id, name="Shop", url="https://shop.example")
    test_db.add(site)
    test_db.commit()
    return site


def run_checks(test_db, website, results, kind="down", every=FIVE):
    """Record checks `every` apart from START, queuing alerts like the tasks do."""
    for i, ok in enumerate(results):
        at = START + i * every
        incident = record_check(
            test_db,
            website.id,
            kind,
            ok=ok,
            at=at,
            error=None if ok else "Answered with HTTP 503",
            status_code=200 if ok else 503,
        )
        if incident:
            test_db.flush()
            alerts_for_incident(test_db, incident, at)
        test_db.commit()
    return sent(test_db)


def sent(test_db) -> list[tuple[str, str]]:
    rows = test_db.exec(select(Notification).order_by(Notification.id)).all()
    return [(n.channel, n.kind) for n in rows]


def prefer(test_db, user, channel, **changes):
    test_db.add(
        NotificationPreference(user_id=user.id, notification_type=channel, **changes)
    )
    test_db.commit()


# --- When a downtime alert goes out --------------------------------------------


def test_one_failed_check_does_not_alert(test_db, website):
    assert run_checks(test_db, website, [DOWN]) == []


def test_a_blip_never_alerts_not_even_back_up(test_db, website):
    window = FLAPPING_WINDOW // FIVE
    assert run_checks(test_db, website, [DOWN] + [UP] * (window + 1)) == []


def test_down_for_the_threshold_alerts_once_by_email(test_db, website):
    assert run_checks(test_db, website, [DOWN, DOWN]) == [("email", "down")]


def test_a_long_outage_still_alerts_once(test_db, website):
    assert run_checks(test_db, website, [DOWN] * 12) == [("email", "down")]


def test_flapping_alerts_once_and_says_back_up_once(test_db, website):
    window = FLAPPING_WINDOW // FIVE
    checks = [DOWN, DOWN, UP, DOWN, UP, DOWN, DOWN, UP] + [UP] * window
    assert run_checks(test_db, website, checks) == [
        ("email", "down"),
        ("email", "back_up"),
    ]


def test_back_up_waits_for_the_flapping_window(test_db, website):
    assert run_checks(test_db, website, [DOWN, DOWN, UP, UP]) == [("email", "down")]


def test_a_higher_threshold_waits_longer(test_db, website, user):
    prefer(test_db, user, NotificationType.EMAIL, threshold_minutes=15)

    assert run_checks(test_db, website, [DOWN] * 3) == []  # 14:00 to 14:10
    assert run_checks(test_db, website, [DOWN] * 4) == [("email", "down")]  # 14:15


def test_a_one_minute_threshold_still_waits_for_the_next_check(test_db, website, user):
    prefer(test_db, user, NotificationType.EMAIL, threshold_minutes=1)
    assert run_checks(test_db, website, [DOWN]) == []


def test_a_zero_threshold_alerts_on_the_first_failed_check(test_db, website, user):
    prefer(test_db, user, NotificationType.EMAIL, threshold_minutes=0)
    assert run_checks(test_db, website, [DOWN]) == [("email", "down")]


def test_email_switched_off_sends_nothing(test_db, website, user):
    prefer(test_db, user, NotificationType.EMAIL, is_enabled=False)
    assert run_checks(test_db, website, [DOWN] * 3) == []


def test_slack_joins_once_a_webhook_is_set(test_db, website, user):
    user.slack_webhook = SLACK
    test_db.add(user)
    test_db.commit()

    assert run_checks(test_db, website, [DOWN, DOWN]) == [
        ("email", "down"),
        ("slack", "down"),
    ]


def test_slack_without_a_webhook_sends_nothing_there(test_db, website, user):
    prefer(test_db, user, NotificationType.SLACK, is_enabled=True)
    assert run_checks(test_db, website, [DOWN, DOWN]) == [("email", "down")]


def test_queued_alerts_are_handed_to_the_sender(test_db, website, queued_sends):
    from app.tasks.uptime_monitor import check_website_uptime

    def unavailable(request):
        return httpx.Response(503, stream=httpx.ByteStream(b""))

    real_client = httpx.Client

    def client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(unavailable), **kwargs)

    # An outage that started 10 minutes ago, then one more failed check.
    incident = Incident(
        website_id=website.id,
        kind="down",
        started_at=datetime.now(timezone.utc) - 2 * FIVE,
        last_failed_at=datetime.now(timezone.utc) - FIVE,
    )
    test_db.add(incident)
    test_db.commit()
    with patch("app.tasks.uptime_monitor.httpx.Client", side_effect=client):
        check_website_uptime.run(website.url, str(website.id), "http")

    [notification] = test_db.exec(select(Notification)).all()
    assert queued_sends == [notification.id]


# --- Certificates ----------------------------------------------------------------


def test_an_invalid_certificate_alerts_at_once(test_db, website):
    assert run_checks(test_db, website, [DOWN], kind="ssl") == [
        ("email", "ssl_invalid")
    ]


def test_a_fixed_certificate_says_so_once(test_db, website):
    day = timedelta(days=1)
    assert run_checks(test_db, website, [DOWN, DOWN, UP], kind="ssl", every=day) == [
        ("email", "ssl_invalid"),
        ("email", "ssl_fixed"),
    ]


def remind(test_db, website, days_left, expires=None):
    now = START
    expires = expires or now + timedelta(days=days_left, hours=1)
    expiry_reminders(test_db, website, expires, "Test CA", now)
    test_db.commit()
    return sent(test_db)


def test_no_reminder_while_far_from_expiry(test_db, website):
    assert remind(test_db, website, 40) == []


def test_reminders_at_30_7_and_1_days_once_each(test_db, website):
    expires = START + timedelta(days=30, hours=1)
    for days_left in (30, 29, 20, 7, 6, 1, 1):
        now = expires - timedelta(days=days_left, hours=1)
        expiry_reminders(test_db, website, expires, "Test CA", now)
        test_db.commit()
    keys = test_db.exec(select(Notification.dedupe_key).order_by(Notification.id)).all()
    assert [k.split(":")[-2] for k in keys] == ["30", "7", "1"]


def test_a_first_check_close_to_expiry_sends_only_the_nearest(test_db, website):
    assert remind(test_db, website, 5) == [("email", "ssl_expiring")]
    [key] = test_db.exec(select(Notification.dedupe_key)).all()
    assert key.split(":")[-2] == "7"


def test_a_renewed_certificate_starts_its_reminders_over(test_db, website):
    first = START + timedelta(days=7, hours=1)
    expiry_reminders(test_db, website, first, "Test CA", START)
    # Renewed, but (oddly) only for a day more: a new expiry date, so the
    # 7-day reminder is due again for the new certificate.
    renewed = first + timedelta(days=1)
    a_day_later = START + timedelta(days=1)
    expiry_reminders(test_db, website, renewed, "Test CA", a_day_later)
    test_db.commit()

    assert sent(test_db) == [("email", "ssl_expiring")] * 2


# --- What the messages say -----------------------------------------------------


def test_the_down_message_says_how_long_and_shows_the_evidence(website):
    incident = Incident(
        website_id=website.id,
        kind="down",
        started_at=START,
        last_failed_at=START + timedelta(minutes=5),
        last_error="Answered with HTTP 503",
    )
    subject, body = messages.down(website, incident, START + timedelta(minutes=6))

    assert subject == "Shop is down"
    assert "has been down for 6 minutes, since 14:00 UTC" in body
    assert "Last check at 14:05 UTC: Answered with HTTP 503." in body
    assert "We'll tell you when it's back." in body


def test_the_back_up_message_mentions_bouncing(website):
    incident = Incident(
        website_id=website.id,
        kind="down",
        started_at=START,
        last_failed_at=START,
        recovered_at=START + timedelta(hours=1, minutes=5),
        times_down=3,
    )
    subject, body = messages.back_up(website, incident)

    assert subject == "Shop is back up"
    assert "It was down for 1 hour 5 minutes, from 14:00 UTC." in body
    assert "It went down 3 times before it settled." in body


def test_the_expiry_message_names_the_day_and_the_issuer(website):
    expires = datetime(2027, 1, 5, 12, 0, tzinfo=timezone.utc)
    subject, body = messages.ssl_expiring(website, expires, 7, "Let's Encrypt")

    assert subject == "The certificate for Shop expires in 7 days"
    assert "expires on 5 January 2027 (issued by Let's Encrypt)" in body


def test_ssl_errors_lose_their_python_wrapping(website):
    incident = Incident(
        website_id=website.id,
        kind="ssl",
        started_at=START,
        last_failed_at=START,
        last_error="[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
        "certificate has expired (_ssl.c:1007)",
    )
    _, body = messages.ssl_invalid(website, incident)

    assert "14:00 UTC: certificate verify failed: certificate has expired.\n" in body


@pytest.mark.parametrize(
    "minutes,words",
    [
        (1, "1 minute"),
        (6, "6 minutes"),
        (65, "1 hour 5 minutes"),
        (60 * 51, "2 days 3 hours"),
    ],
)
def test_durations_read_naturally(minutes, words):
    assert messages.how_long(timedelta(minutes=minutes)) == words


# --- Sending ---------------------------------------------------------------------


def queue_one(test_db, user, website, channel="email") -> Notification:
    notification = Notification(
        user_id=user.id,
        website_id=website.id,
        channel=channel,
        kind="down",
        dedupe_key=f"test:{channel}",
        subject="Shop is down",
        body="Shop has been down for 6 minutes.",
    )
    test_db.add(notification)
    test_db.commit()
    return notification


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "mail.test")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_STARTTLS", "false")
    get_settings.cache_clear()
    server = MagicMock()
    with patch("app.notify.channels.smtplib.SMTP") as connect:
        connect.return_value.__enter__.return_value = server
        yield server
    get_settings.cache_clear()


def test_email_is_sent_to_the_account_address(test_db, user, website, smtp):
    notification = queue_one(test_db, user, website)

    assert send_notification.run(notification.id) == "sent"

    message = smtp.send_message.call_args.args[0]
    assert message["To"] == "owner@example.com"
    assert message["Subject"] == "Shop is down"
    test_db.refresh(notification)
    assert notification.sent_at is not None


def test_a_sent_notification_is_never_sent_again(test_db, user, website, smtp):
    notification = queue_one(test_db, user, website)
    send_notification.run(notification.id)
    send_notification.run(notification.id)

    assert smtp.send_message.call_count == 1


def test_email_without_smtp_fails_with_the_reason(test_db, user, website):
    notification = queue_one(test_db, user, website)

    assert send_notification.run(notification.id) == "failed"
    test_db.refresh(notification)
    assert "SMTP_HOST" in notification.error


def test_a_provider_error_is_retried(test_db, user, website, smtp):
    smtp.send_message.side_effect = ConnectionError("Connection reset")
    notification = queue_one(test_db, user, website)

    # Called directly, Celery's retry re-raises instead of queueing.
    with pytest.raises(ConnectionError):
        send_notification.run(notification.id)
    test_db.refresh(notification)
    assert (notification.status, notification.attempts) == ("pending", 1)


def test_slack_posts_to_the_webhook(test_db, user, website):
    user.slack_webhook = SLACK
    test_db.add(user)
    test_db.commit()
    notification = queue_one(test_db, user, website, channel="slack")
    posted = []

    def fake_post(url, json, timeout):
        posted.append((url, json["text"]))
        return httpx.Response(200, request=httpx.Request("POST", url))

    with patch("app.notify.channels.httpx.post", side_effect=fake_post):
        assert send_notification.run(notification.id) == "sent"

    assert posted == [(SLACK, "*Shop is down*\nShop has been down for 6 minutes.")]


# --- API -------------------------------------------------------------------------


def test_preferences_start_from_the_defaults(client, logged_in_user):
    response = client.get(
        "/notification-preferences", headers=logged_in_user["headers"]
    )

    assert response.json() == {
        "email": {"enabled": True, "threshold_minutes": 5},
        "slack": {"enabled": True, "threshold_minutes": 5},
        "slack_webhook_set": False,  # Slack waits for a webhook
    }


def test_preferences_can_be_changed(client, logged_in_user):
    headers = logged_in_user["headers"]
    change = {"email": {"threshold_minutes": 15}, "slack": {"enabled": False}}

    response = client.put("/notification-preferences", json=change, headers=headers)

    assert response.status_code == 200
    assert response.json()["email"] == {"enabled": True, "threshold_minutes": 15}
    assert response.json()["slack"]["enabled"] is False
    again = client.get("/notification-preferences", headers=headers).json()
    assert again["email"]["threshold_minutes"] == 15


def test_a_threshold_must_be_sensible(client, logged_in_user):
    response = client.put(
        "/notification-preferences",
        json={"email": {"threshold_minutes": -1}},
        headers=logged_in_user["headers"],
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "webhook",
    [
        "http://hooks.slack.com/services/x",
        "https://evil.example/hook",
        "https://10.0.0.5/",
    ],
)
def test_only_slack_webhooks_are_accepted(client, logged_in_user, webhook):
    response = client.patch(
        "/user/me", json={"slack_webhook": webhook}, headers=logged_in_user["headers"]
    )
    assert response.status_code == 422


def test_incidents_show_their_alerts(client, test_db, logged_in_user):
    me = logged_in_user["user"]
    me.slack_webhook = SLACK
    site = Website(id=uuid4(), user_id=me.id, name="Shop", url="https://shop.example")
    test_db.add_all([me, site])
    test_db.commit()
    run_checks(test_db, site, [DOWN, DOWN])

    response = client.get("/incidents", headers=logged_in_user["headers"])

    [incident] = response.json()["data"]
    assert [(a["channel"], a["kind"], a["status"]) for a in incident["alerts"]] == [
        ("email", "down", "pending"),
        ("slack", "down", "pending"),
    ]


def test_an_invalid_certificate_check_hands_its_alert_to_the_sender(
    test_db, website, queued_sends
):
    """The whole path in the SSL task, with production-like sessions. This
    crashed in the end-to-end run: the id was read after the session closed."""
    from app.tasks.ssl_checker import check_ssl_status_task

    with patch(
        "app.tasks.ssl_checker.read_certificate",
        side_effect=Exception("certificate has expired"),
    ):
        check_ssl_status_task.run(website.url, str(website.id))

    [notification] = test_db.exec(select(Notification)).all()
    assert notification.kind == "ssl_invalid"
    assert queued_sends == [notification.id]


def test_the_scheduler_sends_notifications_left_unqueued(
    test_db, user, website, queued_sends
):
    from app.tasks.uptime_monitor import schedule_uptime_checks

    stuck = queue_one(test_db, user, website)
    stuck.created_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    retrying = queue_one(test_db, user, website, channel="slack")
    retrying.created_at, retrying.attempts = stuck.created_at, 1
    fresh = Notification(
        user_id=user.id,
        website_id=website.id,
        channel="email",
        kind="down",
        dedupe_key="test:fresh",
        subject="s",
        body="b",
    )
    test_db.add_all([stuck, retrying, fresh])
    test_db.commit()

    with patch("app.tasks.uptime_monitor.check_website_uptime.delay") as check:
        schedule_uptime_checks.run()

    assert queued_sends == [stuck.id]
    check.assert_called_once()  # the website was due a check too
