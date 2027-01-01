"""A site that refuses checks (401, 403, 429) is neither up nor down (#176)."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlmodel import Session, select

from app.api.v1.models import Incident, UptimeLog, User, Website
from app.dashboard import build
from app.tasks.uptime_monitor import check_website_uptime
from tests.test_tasks import answer, website_answering

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def site(test_db: Session) -> Website:
    user = User(id=uuid4(), email=f"owner-{uuid4()}@example.com", password_hash="x")
    website = Website(
        id=uuid4(), user_id=user.id, name="Reddit", url="https://example.com"
    )
    test_db.add_all([user, website])
    test_db.commit()
    return website


def check(site, status_code):
    with website_answering(lambda request: answer(status_code)):
        return check_website_uptime.run(site.url, str(site.id), "http")


def logs(test_db, site):
    return test_db.exec(select(UptimeLog).where(UptimeLog.website_id == site.id)).all()


def incidents(test_db, site):
    return test_db.exec(select(Incident).where(Incident.website_id == site.id)).all()


# --- recording ---------------------------------------------------------------------


@pytest.mark.parametrize("code", [401, 403, 429])
def test_a_refusal_is_recorded_as_refused_with_no_incident_or_alert(
    test_db, site, queued_sends, code
):
    result = check(site, code)
    [log] = logs(test_db, site)
    assert (log.refused, log.is_up, log.status_code) == (True, False, code)
    assert log.error_message.startswith(f"Refused the check with HTTP {code}")
    assert result == {"website_id": str(site.id), "is_up": None, "refused": True}
    assert incidents(test_db, site) == []
    assert queued_sends == []


@pytest.mark.parametrize("code", [404, 410, 500, 503])
def test_other_errors_are_still_down(test_db, site, code):
    check(site, code)
    [log] = logs(test_db, site)
    assert (log.refused, log.is_up) == (False, False)
    assert len(incidents(test_db, site)) == 1


def test_refusals_neither_close_nor_extend_an_open_outage(test_db, site, queued_sends):
    check(site, 503)
    [incident] = incidents(test_db, site)
    failed_before = incident.failed_checks
    for _ in range(3):
        check(site, 403)
    test_db.refresh(incident)
    assert incident.recovered_at is None and incident.resolved_at is None
    assert incident.failed_checks == failed_before
    # Only the first down alert may have been queued; no "back up".
    assert len(queued_sends) <= 1


# --- the dashboard -------------------------------------------------------------------


def add_check(
    test_db, site, minutes_ago, *, up=False, refused=False, code=None, ms=None
):
    test_db.add(
        UptimeLog(
            website_id=site.id,
            timestamp=NOW - timedelta(minutes=minutes_ago),
            is_up=up,
            refused=refused,
            status_code=code,
            response_time=ms,
            error_message=None
            if up
            else ("Refused the check with HTTP 403" if refused else "Down"),
        )
    )
    test_db.commit()


def dashboard_site(test_db, site):
    return build(test_db, [site], "24h", now=NOW)["sites"][0]


def test_the_dashboard_says_refusing_since_the_first_refusal(test_db, site):
    add_check(test_db, site, 30, up=True, code=200, ms=90)
    add_check(test_db, site, 20, up=True, code=200, ms=110)
    add_check(test_db, site, 15, refused=True, code=403, ms=40)
    add_check(test_db, site, 10, refused=True, code=403, ms=40)
    shown = dashboard_site(test_db, site)
    assert shown["status"] == "refusing"
    assert shown["status_since"] == NOW - timedelta(minutes=15)
    assert shown["last_error"].startswith("Refused the check with HTTP 403")


def test_refused_checks_are_left_out_of_uptime_and_the_dots(test_db, site):
    add_check(test_db, site, 30, up=True, code=200, ms=90)
    add_check(test_db, site, 20, up=True, code=200, ms=110)
    add_check(test_db, site, 15, refused=True, code=403)
    add_check(test_db, site, 10, refused=True, code=403)
    shown = dashboard_site(test_db, site)
    assert shown["checks"] == 2
    assert shown["uptime_percent"] == 100.0
    assert shown["recent_checks"] == [True, True]
    summary = build(test_db, [site], "24h", now=NOW)["summary"]
    assert summary["by_status"]["refusing"] == 1


def test_a_real_answer_after_refusals_ends_refusing(test_db, site):
    add_check(test_db, site, 20, refused=True, code=403)
    add_check(test_db, site, 10, up=True, code=200, ms=90)
    assert dashboard_site(test_db, site)["status"] == "up"


def test_an_open_outage_wins_over_refusing(test_db, site):
    add_check(test_db, site, 20, code=503)
    test_db.add(
        Incident(
            website_id=site.id,
            kind="down",
            started_at=NOW - timedelta(minutes=20),
            last_failed_at=NOW - timedelta(minutes=20),
            failed_checks=1,
        )
    )
    test_db.commit()
    add_check(test_db, site, 5, refused=True, code=403)
    assert dashboard_site(test_db, site)["status"] == "down"


# --- the API --------------------------------------------------------------------------


def test_failed_checks_leave_out_refusals_and_logs_say_refused(
    client, test_db, logged_in_user, test_website
):
    add_check(test_db, test_website, 20, code=503)
    add_check(test_db, test_website, 10, refused=True, code=403)
    path = f"/websites/{test_website.id}/uptime-logs"
    headers = logged_in_user["headers"]

    failed = client.get(path, params={"is_up": "false"}, headers=headers).json()["data"]
    assert [c["status_code"] for c in failed] == [503]

    every = client.get(path, headers=headers).json()["data"]
    assert [(c["status_code"], c["refused"]) for c in every] == [
        (503, False),
        (403, True),
    ]
