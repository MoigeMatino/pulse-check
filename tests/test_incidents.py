"""Incidents: one per outage, however many checks fail (see app/incidents.py).

Most tests feed record_check a sequence of checks at chosen times, five
minutes apart like the real schedule, and look at the incidents that result.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from sqlmodel import Session, select

from app.api.v1.models import Incident, Notification, SSLLog, UptimeLog, User, Website
from app.incidents import (
    FLAPPING_WINDOW,
    record_check,
    resolve_quiet_incidents,
    state_of,
)
from app.tasks.ssl_checker import check_ssl_status_task
from app.tasks.uptime_monitor import check_website_uptime
from app.utils.generic import as_utc
from app.utils.network import BlockedAddressError

START = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
UP, DOWN = True, False


@pytest.fixture
def website(test_db: Session) -> Website:
    user = User(id=uuid4(), email="owner@example.com", password_hash="x")
    site = Website(id=uuid4(), user_id=user.id, name="Shop", url="https://shop.example")
    test_db.add_all([user, site])
    test_db.commit()
    return site


def run_checks(test_db, website, results, every=timedelta(minutes=5)):
    """Record one check per result, `every` apart, starting at START."""
    for i, ok in enumerate(results):
        record_check(
            test_db,
            website.id,
            "down",
            ok=ok,
            at=START + i * every,
            error=None if ok else "Answered with HTTP 503",
            status_code=200 if ok else 503,
        )
        test_db.commit()
    return test_db.exec(select(Incident).order_by(Incident.id)).all()


def test_all_good_means_no_incident(test_db, website):
    assert run_checks(test_db, website, [UP, UP, UP]) == []


def test_a_failed_check_opens_an_incident(test_db, website):
    [incident] = run_checks(test_db, website, [UP, DOWN])

    assert state_of(incident) == "open"
    assert incident.started_at.replace(tzinfo=timezone.utc) == START + timedelta(
        minutes=5
    )
    assert incident.last_error == "Answered with HTTP 503"
    assert incident.last_status_code == 503


def test_a_long_outage_is_one_incident(test_db, website):
    [incident] = run_checks(test_db, website, [DOWN] * 6)

    assert state_of(incident) == "open"
    assert incident.failed_checks == 6
    assert incident.times_down == 1


def test_a_good_check_starts_recovery_but_does_not_end_it(test_db, website):
    [incident] = run_checks(test_db, website, [DOWN, DOWN, UP])

    assert state_of(incident) == "recovering"
    assert incident.recovered_at is not None


def test_staying_up_for_the_whole_window_resolves_it(test_db, website):
    checks_in_window = FLAPPING_WINDOW // timedelta(minutes=5)  # 6
    [incident] = run_checks(test_db, website, [DOWN] + [UP] * (checks_in_window + 1))

    assert state_of(incident) == "resolved"
    up_for = incident.resolved_at - incident.recovered_at
    assert up_for == FLAPPING_WINDOW


def test_flapping_is_one_incident_that_counts_the_bounces(test_db, website):
    # 14:00 down, up, down, up, down, up ... the afternoon from the plan.
    [incident] = run_checks(test_db, website, [DOWN, UP, DOWN, UP, DOWN, UP])

    assert state_of(incident) == "recovering"
    assert incident.times_down == 3
    assert incident.failed_checks == 3


def test_down_again_after_the_window_is_a_new_incident(test_db, website):
    checks_in_window = FLAPPING_WINDOW // timedelta(minutes=5)
    first, second = run_checks(
        test_db, website, [DOWN] + [UP] * (checks_in_window + 1) + [DOWN]
    )

    assert state_of(first) == "resolved"
    assert state_of(second) == "open"


def test_ssl_incidents_resolve_on_the_first_valid_certificate(test_db, website):
    day = timedelta(days=1)
    record_check(test_db, website.id, "ssl", ok=False, at=START, error="expired")
    record_check(test_db, website.id, "ssl", ok=True, at=START + day)
    test_db.commit()

    [incident] = test_db.exec(select(Incident)).all()
    assert state_of(incident) == "resolved"


def test_downtime_and_ssl_incidents_are_separate(test_db, website):
    record_check(test_db, website.id, "down", ok=False, at=START)
    record_check(test_db, website.id, "ssl", ok=False, at=START)
    test_db.commit()

    kinds = sorted(i.kind for i in test_db.exec(select(Incident)).all())
    assert kinds == ["down", "ssl"]


def test_a_site_no_longer_checked_does_not_stay_recovering(test_db, website):
    [incident] = run_checks(test_db, website, [DOWN, UP])

    assert resolve_quiet_incidents(test_db, START + timedelta(minutes=10)) == []
    later = START + timedelta(minutes=5) + FLAPPING_WINDOW
    assert resolve_quiet_incidents(test_db, later) == [incident]
    test_db.commit()
    test_db.refresh(incident)
    assert state_of(incident) == "resolved"


# --- The checks feed incidents -----------------------------------------------


def test_a_failed_uptime_check_opens_an_incident(test_db, website):
    def unavailable(request):
        return httpx.Response(503, stream=httpx.ByteStream(b""))

    real_client = httpx.Client

    def client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(unavailable), **kwargs)

    with patch("app.tasks.uptime_monitor.httpx.Client", side_effect=client):
        check_website_uptime.run(website.url, str(website.id), "http")

    [incident] = test_db.exec(select(Incident)).all()
    assert (incident.kind, state_of(incident)) == ("down", "open")
    assert incident.last_error == "Answered with HTTP 503"


def test_a_failed_ssl_check_opens_an_incident(test_db, website):
    with patch(
        "app.tasks.ssl_checker.public_addresses",
        side_effect=BlockedAddressError("shop.example points to a private address"),
    ):
        check_ssl_status_task.run(website.url, str(website.id))

    [incident] = test_db.exec(select(Incident)).all()
    assert (incident.kind, state_of(incident)) == ("ssl", "open")


# --- API -----------------------------------------------------------------------


@pytest.fixture
def my_site(test_db, logged_in_user) -> Website:
    site = Website(
        id=uuid4(),
        user_id=logged_in_user["user"].id,
        name="Shop",
        url="https://shop.example",
    )
    test_db.add(site)
    test_db.commit()
    return site


def test_incidents_list_unresolved_first(client, test_db, logged_in_user, my_site):
    long_ago = START - timedelta(days=3)
    test_db.add_all(
        [
            Incident(
                website_id=my_site.id,
                kind="down",
                started_at=long_ago,
                last_failed_at=long_ago,
                recovered_at=long_ago + timedelta(minutes=12),
                resolved_at=long_ago + timedelta(minutes=42),
            ),
            Incident(
                website_id=my_site.id,
                kind="down",
                started_at=START,
                last_failed_at=START,
            ),
        ]
    )
    test_db.commit()

    response = client.get("/incidents", headers=logged_in_user["headers"])

    assert response.status_code == 200
    states = [i["state"] for i in response.json()["data"]]
    assert states == ["open", "resolved"]
    resolved = response.json()["data"][1]
    assert resolved["duration_seconds"] == 12 * 60
    assert resolved["website_name"] == "Shop"

    active = client.get(
        "/incidents", params={"active_only": True}, headers=logged_in_user["headers"]
    )
    assert [i["state"] for i in active.json()["data"]] == ["open"]


def test_a_websites_incidents(client, test_db, logged_in_user, my_site):
    test_db.add(
        Incident(
            website_id=my_site.id, kind="ssl", started_at=START, last_failed_at=START
        )
    )
    test_db.commit()

    response = client.get(
        f"/websites/{my_site.id}/incidents", headers=logged_in_user["headers"]
    )
    assert [i["kind"] for i in response.json()["data"]] == ["ssl"]


# --- Deleting a website --------------------------------------------------------


def test_deleting_a_website_deletes_its_history(
    client, test_db, logged_in_user, my_site
):
    test_db.add_all(
        [
            UptimeLog(website_id=my_site.id, timestamp=START, is_up=False),
            SSLLog(website_id=my_site.id, is_valid=False),
            Incident(
                website_id=my_site.id,
                kind="down",
                started_at=START,
                last_failed_at=START,
            ),
        ]
    )
    test_db.commit()

    response = client.delete(
        f"/websites/{my_site.id}", headers=logged_in_user["headers"]
    )

    assert response.status_code == 204
    test_db.expire_all()
    for model in (UptimeLog, SSLLog, Incident):
        assert test_db.exec(select(model)).all() == []


# --- Checks stopped (#142) --------------------------------------------------------


def open_down(test_db, site, recovered=False):
    incident = Incident(
        website_id=site.id,
        kind="down",
        started_at=START,
        last_failed_at=START + timedelta(minutes=10),
        recovered_at=START + timedelta(minutes=15) if recovered else None,
        failed_checks=3,
        last_error="Answered with HTTP 503",
    )
    test_db.add(incident)
    test_db.commit()
    return incident


def test_pausing_a_site_that_is_down_ends_its_incident(
    client, test_db, logged_in_user, my_site, queued_sends
):
    incident = open_down(test_db, my_site)

    response = client.patch(
        f"/websites/{my_site.id}",
        json={"is_active": False},
        headers=logged_in_user["headers"],
    )

    assert response.status_code == 200
    test_db.refresh(incident)
    assert state_of(incident) == "resolved"
    assert incident.recovered_at is None  # we never saw it come back
    assert queued_sends == []  # so no "back up" alert
    listed = client.get("/incidents", headers=logged_in_user["headers"]).json()
    [read] = listed["data"]
    assert read["ended_by"] == "checks_stopped"
    # SQLite drops the zone that Postgres keeps; either way it's UTC.
    paused_at = as_utc(datetime.fromisoformat(read["resolved_at"]))
    assert read["duration_seconds"] == int((paused_at - START).total_seconds())


def test_a_settling_incident_is_left_for_the_sweep(
    client, test_db, logged_in_user, my_site
):
    """It came back: the sweep resolves it after the window, as usual."""
    incident = open_down(test_db, my_site, recovered=True)

    client.patch(
        f"/websites/{my_site.id}",
        json={"is_active": False},
        headers=logged_in_user["headers"],
    )

    test_db.refresh(incident)
    assert state_of(incident) == "recovering"


def test_stopping_certificate_checks_ends_only_the_certificate_incident(
    client, test_db, logged_in_user, my_site
):
    down = open_down(test_db, my_site)
    ssl = Incident(
        website_id=my_site.id,
        kind="ssl",
        started_at=START,
        last_failed_at=START,
        last_error="certificate has expired",
    )
    test_db.add(ssl)
    test_db.commit()

    client.patch(
        f"/websites/{my_site.id}",
        json={"ssl_check_enabled": False},
        headers=logged_in_user["headers"],
    )

    test_db.refresh(down)
    test_db.refresh(ssl)
    assert state_of(ssl) == "resolved"
    assert state_of(down) == "open"


def test_renaming_leaves_incidents_alone(client, test_db, logged_in_user, my_site):
    incident = open_down(test_db, my_site)

    client.patch(
        f"/websites/{my_site.id}",
        json={"name": "New name"},
        headers=logged_in_user["headers"],
    )

    test_db.refresh(incident)
    assert state_of(incident) == "open"


def test_an_incident_ended_by_stopping_checks_never_says_back_up(test_db, website):
    from app.alerts import alerts_for_incident

    incident = open_down(test_db, website)
    # The "down" email went out, so an ordinary resolution would say "back up".
    test_db.add(
        Notification(
            user_id=website.user_id,
            website_id=website.id,
            incident_id=incident.id,
            channel="email",
            kind="down",
            dedupe_key=f"incident:{incident.id}:email:down",
            subject="Shop is down",
            body="-",
            status="sent",
        )
    )
    incident.resolved_at = START + timedelta(hours=1)  # ended, never recovered
    test_db.add(incident)
    test_db.commit()

    assert alerts_for_incident(test_db, incident, START + timedelta(hours=1)) == []
