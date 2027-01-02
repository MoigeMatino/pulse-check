"""The dashboard's numbers: worked out by hand here, then compared.

`build` takes `now`, so every test uses a fixed moment, NOW, and checks
placed five minutes apart before it, like the real schedule.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlmodel import Session

from app.api.v1.models import Incident, UptimeLog, User, Website
from app.dashboard import RANGES, build, percentile, window

NOW = datetime(2026, 12, 29, 14, 10, tzinfo=timezone.utc)
FIVE = timedelta(minutes=5)


# A site's certificate facts (#206) when no certificate check has been logged.
NO_DETAILS = {
    "issuer": None,
    "issuer_org": None,
    "key": None,
    "tls_version": None,
    "names": [],
    "lifetime_days": None,
    "next_renewal_at": None,
    "renewals_this_year": 0,
    "renewed_days_left": None,
    "invalid_times": 0,
    "invalid_seconds": 0,
    "shorter_limit": None,
}


@pytest.fixture
def owner(test_db: Session) -> User:
    user = User(id=uuid4(), email="owner@example.com", password_hash="x")
    test_db.add(user)
    test_db.commit()
    return user


def add_site(test_db, owner, name, **fields) -> Website:
    site = Website(
        id=uuid4(), user_id=owner.id, name=name, url=f"https://{name}.example", **fields
    )
    test_db.add(site)
    test_db.commit()
    return site


def add_checks(test_db, site, results, ending=NOW):
    """results is oldest first: a number of milliseconds for a good check,
    None for a failed one. The last check is at `ending`."""
    for i, ms in enumerate(reversed(results)):
        test_db.add(
            UptimeLog(
                website_id=site.id,
                timestamp=ending - i * FIVE,
                is_up=ms is not None,
                response_time=ms,
                status_code=200 if ms is not None else 503,
                error_message=None if ms is not None else "Answered with HTTP 503",
            )
        )
    test_db.commit()


def dashboard(test_db, sites, range_name="24h"):
    return build(test_db, sites, range_name, now=NOW)


# --- Time ranges -----------------------------------------------------------------


@pytest.mark.parametrize("name,buckets", [("24h", 48), ("7d", 56), ("30d", 60)])
def test_each_range_gives_about_fifty_points(name, buckets):
    start, count = window(RANGES[name], NOW)
    assert count == buckets
    assert start + count * RANGES[name].bucket >= NOW


def test_buckets_line_up_so_charts_dont_shift_between_loads():
    start, _ = window(RANGES["24h"], NOW)
    later, _ = window(RANGES["24h"], NOW + timedelta(minutes=7))
    assert start == datetime(2026, 12, 28, 14, 30, tzinfo=timezone.utc)
    assert later == start  # same half hour, same buckets


def test_percentiles_are_values_that_were_measured():
    times = [100, 120, 130, 900]
    assert percentile(times, 0.5) == 120
    assert percentile(times, 0.95) == 900
    assert percentile([], 0.5) is None


# --- One site --------------------------------------------------------------------


def test_uptime_and_response_times(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_checks(test_db, site, [100, 200, None, 300, 400])

    [s] = dashboard(test_db, [site])["sites"]

    assert s["checks"] == 5
    assert s["uptime_percent"] == 80.0
    assert (s["response_ms_p50"], s["response_ms_p95"]) == (200, 400)
    assert s["status"] == "up"
    assert s["last_checked"] == NOW


def test_checks_before_the_range_are_left_out(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_checks(test_db, site, [None], ending=NOW - timedelta(days=2))
    add_checks(test_db, site, [100])

    [s] = dashboard(test_db, [site])["sites"]

    assert (s["checks"], s["uptime_percent"]) == (1, 100.0)


def test_the_series_counts_checks_and_leaves_empty_buckets_empty(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_checks(test_db, site, [100, None, 300])  # 14:00, 14:05, 14:10

    points = dashboard(test_db, [site])["sites"][0]["series"]

    filled = [p for p in points if p["checks"]]
    assert [(p["start"].hour, p["start"].minute) for p in filled] == [(14, 0)]
    assert filled[0] == {
        "start": datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc),
        "checks": 3,
        "failed": 1,
        "avg_ms": 200,
        "max_ms": 300,
        "median_ms": 100,  # nearest rank: the lower of the two good checks
        "usual_ms": None,  # no history before the range
        "ratio": None,
        "unusual": False,
        "phases": None,  # these checks didn't measure phases (#203)
    }
    empty = points[0]
    assert (empty["checks"], empty["avg_ms"], empty["max_ms"]) == (0, None, None)


def test_a_site_quiet_in_the_range_shows_its_last_check(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_checks(test_db, site, [None], ending=NOW - timedelta(days=3))

    [s] = dashboard(test_db, [site])["sites"]

    assert s["uptime_percent"] is None  # no checks in the range: no number
    assert s["status"] == "down"
    assert s["last_error"] == "Answered with HTTP 503"


# --- Status and order ------------------------------------------------------------


def open_incident(test_db, site, kind="down", recovered=False, error=None):
    incident = Incident(
        website_id=site.id,
        kind=kind,
        started_at=NOW - timedelta(minutes=20),
        last_failed_at=NOW - timedelta(minutes=10),
        recovered_at=NOW - FIVE if recovered else None,
        times_down=2,
        last_error=error,
    )
    test_db.add(incident)
    test_db.commit()
    return incident


def test_sites_needing_attention_come_first(test_db, owner):
    fine = add_site(test_db, owner, "a-fine")
    add_checks(test_db, fine, [100])
    paused = add_site(test_db, owner, "b-paused", is_active=False)
    new = add_site(test_db, owner, "c-new")
    bouncing = add_site(test_db, owner, "d-bouncing")
    add_checks(test_db, bouncing, [None, 100])
    open_incident(test_db, bouncing, recovered=True)
    broken = add_site(test_db, owner, "e-broken")
    add_checks(test_db, broken, [None, None])
    open_incident(test_db, broken)

    result = dashboard(test_db, [fine, paused, new, bouncing, broken])

    assert [(s["name"], s["status"]) for s in result["sites"]] == [
        ("e-broken", "down"),
        ("d-bouncing", "recovering"),
        ("c-new", "waiting"),
        ("a-fine", "up"),
        ("b-paused", "paused"),
    ]
    assert result["summary"]["by_status"] == {
        "down": 1,
        "recovering": 1,
        "refusing": 0,
        "waiting": 1,
        "up": 1,
        "paused": 1,
    }
    assert result["summary"]["open_incidents"] == 2
    [incident] = result["sites"][0]["open_incidents"]
    assert (incident["kind"], incident["state"], incident["times_down"]) == (
        "down",
        "open",
        2,
    )


def test_the_summary_uptime_weighs_every_check(test_db, owner):
    a = add_site(test_db, owner, "a")
    add_checks(test_db, a, [100] * 9 + [None])  # 90%
    b = add_site(test_db, owner, "b")
    add_checks(test_db, b, [100, 100])  # 100%, but only two checks

    summary = dashboard(test_db, [a, b])["summary"]

    assert (summary["checks"], summary["uptime_percent"]) == (12, 91.67)


def test_no_sites_no_numbers(test_db):
    result = dashboard(test_db, [])
    assert result["sites"] == []
    assert result["summary"]["uptime_percent"] is None


# --- Certificates ----------------------------------------------------------------


def test_certificate_days_left_and_warnings(test_db, owner):
    later = add_site(test_db, owner, "a", ssl_expiry_date=NOW + timedelta(days=90))
    soon = add_site(test_db, owner, "b", ssl_expiry_date=NOW + timedelta(days=12))
    unchecked = add_site(test_db, owner, "c")
    broken = add_site(test_db, owner, "d", ssl_expiry_date=NOW + timedelta(days=90))
    open_incident(test_db, broken, kind="ssl", error="certificate has expired")
    switched_off = add_site(
        test_db,
        owner,
        "e",
        ssl_expiry_date=NOW + timedelta(days=5),
        ssl_check_enabled=False,
    )

    result = dashboard(test_db, [later, soon, unchecked, broken, switched_off])
    certs = {s["name"]: s["certificate"] for s in result["sites"]}

    assert certs["a"] == {
        "valid": True,
        "days_left": 90,
        "warning_days": 30,
        "error": None,
        "check_enabled": True,
        # No daily history yet: nothing to learn the renewal point from.
        "renewal": {
            "state": "learning",
            "usual_days_left": None,
            "late_by_days": None,
            "renewals": [],
            "certificates": [],  # no certificate checks logged in this test
            "details": NO_DETAILS,
        },
    }
    assert certs["b"]["days_left"] == 12
    assert certs["c"]["valid"] is None
    assert certs["d"] == {
        "valid": False,
        "days_left": None,
        "warning_days": 30,
        "error": "certificate has expired",
        "check_enabled": True,
        "renewal": {
            "state": "unknown",  # broken, not late: its own incident says so
            "usual_days_left": None,
            "late_by_days": None,
            "renewals": [],
            "certificates": [],  # no certificate checks logged in this test
            # Broken for the last 20 minutes: its open incident.
            "details": {**NO_DETAILS, "invalid_times": 1, "invalid_seconds": 1200},
        },
    }
    assert certs["e"]["check_enabled"] is False
    # b and d. Not e: its checks are off, so 5 days left is old news.
    assert result["summary"]["certificates_needing_attention"] == 2


# --- API -------------------------------------------------------------------------


def test_the_dashboard_shows_your_sites(client, test_db, logged_in_user):
    site = add_site(test_db, logged_in_user["user"], "shop")
    add_checks(test_db, site, [100], ending=datetime.now(timezone.utc))

    response = client.get(
        "/dashboard", params={"range": "7d"}, headers=logged_in_user["headers"]
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["range"], body["bucket_seconds"]) == ("7d", 3 * 3600)
    [s] = body["sites"]
    assert (s["name"], s["status"], s["checks"], len(s["series"])) == (
        "shop",
        "up",
        1,
        56,
    )


def test_one_website_only(client, test_db, logged_in_user):
    mine = add_site(test_db, logged_in_user["user"], "shop")
    add_site(test_db, logged_in_user["user"], "blog")

    response = client.get(
        "/dashboard",
        params={"website_id": str(mine.id)},
        headers=logged_in_user["headers"],
    )

    assert [s["name"] for s in response.json()["sites"]] == ["shop"]


def test_an_unknown_range_is_refused(client, logged_in_user):
    response = client.get(
        "/dashboard", params={"range": "1y"}, headers=logged_in_user["headers"]
    )
    assert response.status_code == 422


# --- Added for the dashboard page (M3b) ------------------------------------------


def test_recent_checks_are_the_latest_oldest_first(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_checks(test_db, site, [100] * 50 + [None, 100])

    [s] = dashboard(test_db, [site])["sites"]

    assert len(s["recent_checks"]) == 48
    assert s["recent_checks"][-3:] == [True, False, True]


def test_status_since(test_db, owner):
    steady = add_site(test_db, owner, "a-steady")
    add_checks(test_db, steady, [100] * 3)  # first check at 14:00
    broken = add_site(test_db, owner, "b-broken")
    add_checks(test_db, broken, [None, None])
    open_incident(test_db, broken)  # started 13:50
    back = add_site(test_db, owner, "c-back")
    add_checks(test_db, back, [100] * 4)
    test_db.add(
        Incident(
            website_id=back.id,
            kind="down",
            started_at=NOW - timedelta(hours=3),
            last_failed_at=NOW - timedelta(hours=3),
            recovered_at=NOW - timedelta(hours=2),
            resolved_at=NOW - timedelta(minutes=90),
        )
    )
    test_db.commit()

    since = {
        s["name"]: s["status_since"]
        for s in dashboard(test_db, [steady, broken, back])["sites"]
    }

    assert since == {
        "a-steady": NOW - 2 * FIVE,
        "b-broken": NOW - timedelta(minutes=20),
        "c-back": NOW - timedelta(hours=2),
    }


def test_the_summary_series_adds_sites_together(test_db, owner):
    a = add_site(test_db, owner, "a")
    add_checks(test_db, a, [100, 100, 100])  # 14:00 bucket: three at 100 ms
    b = add_site(test_db, owner, "b")
    add_checks(test_db, b, [400, None, None])  # one at 400 ms, two failed

    points = dashboard(test_db, [a, b])["summary"]["series"]
    [point] = [p for p in points if p["checks"]]

    assert (point["checks"], point["failed"]) == (6, 2)
    assert point["avg_ms"] == 175  # (3 × 100 + 1 × 400) / 4 good checks
    assert point["max_ms"] == 400


def test_a_past_range_ignores_later_checks(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_checks(test_db, site, [100] * 3, ending=NOW - timedelta(days=7))
    add_checks(test_db, site, [None] * 3)  # this week's outage

    week_ago = build(test_db, [site], "24h", now=NOW - timedelta(days=7))
    [s] = week_ago["sites"]

    assert (s["checks"], s["uptime_percent"], s["status"]) == (3, 100.0, "up")
    assert s["recent_checks"] == [True, True, True]


def test_until_must_not_be_in_the_future(client, logged_in_user):
    later = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    response = client.get(
        "/dashboard", params={"until": later}, headers=logged_in_user["headers"]
    )
    assert response.status_code == 422


def test_until_in_another_zone_is_converted(client, test_db, logged_in_user):
    site = add_site(test_db, logged_in_user["user"], "shop")
    add_checks(
        test_db, site, [100], ending=datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    )
    add_checks(
        test_db, site, [100], ending=datetime(2026, 12, 1, 11, 0, tzinfo=timezone.utc)
    )

    # 12:30 in Nairobi (UTC+3) is 09:30 UTC: the 09:00 check is in range, the
    # 11:00 one is not. Read as 12:30 UTC, both would be.
    response = client.get(
        "/dashboard",
        params={"until": "2026-12-01T12:30:00+03:00"},
        headers=logged_in_user["headers"],
    )

    [s] = response.json()["sites"]
    assert s["checks"] == 1
    assert response.json()["generated_at"].startswith("2026-12-01T09:30")


# --- Where the time went (#203) ----------------------------------------------------


def add_phased(test_db, site, phases, ending=NOW, is_up=True):
    """phases is oldest first: (connect, tls, wait, download) per check."""
    for i, (connect, tls, wait, download) in enumerate(reversed(phases)):
        test_db.add(
            UptimeLog(
                website_id=site.id,
                timestamp=ending - i * timedelta(minutes=1),
                is_up=is_up,
                response_time=connect + (tls or 0) + wait + download,
                status_code=200 if is_up else 503,
                connect_ms=connect,
                tls_ms=tls,
                wait_ms=wait,
                download_ms=download,
            )
        )
    test_db.commit()


def test_each_bucket_gives_the_median_of_each_phase(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_phased(test_db, site, [(10, 20, 100, 5), (30, 40, 300, 7), (20, 30, 200, 9)])
    # A failed check is left out, as it is from the response time.
    add_phased(
        test_db,
        site,
        [(999, 999, 999, 999)],
        ending=NOW - timedelta(minutes=3),
        is_up=False,
    )

    point = dashboard(test_db, [site])["sites"][0]["series"][-1]
    assert point["phases"] == {
        "connect_ms": 20,
        "tls_ms": 30,
        "wait_ms": 200,
        "download_ms": 7,
    }


def test_checks_from_before_phases_were_measured_have_none(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_checks(test_db, site, [120, 130])
    assert dashboard(test_db, [site])["sites"][0]["series"][-1]["phases"] is None


def test_plain_http_has_no_handshake_in_the_dashboard(test_db, owner):
    site = add_site(test_db, owner, "shop")
    add_phased(test_db, site, [(10, None, 100, 5)])
    point = dashboard(test_db, [site])["sites"][0]["series"][-1]
    assert point["phases"] == {
        "connect_ms": 10,
        "tls_ms": None,
        "wait_ms": 100,
        "download_ms": 5,
    }


def test_the_dashboard_api_gives_the_phases(client, test_db, logged_in_user):
    site = add_site(test_db, logged_in_user["user"], "shop")
    add_phased(test_db, site, [(10, 20, 100, 5)], ending=datetime.now(timezone.utc))
    body = client.get("/dashboard", headers=logged_in_user["headers"]).json()
    assert body["sites"][0]["series"][-1]["phases"] == {
        "connect_ms": 10,
        "tls_ms": 20,
        "wait_ms": 100,
        "download_ms": 5,
    }
    assert (
        body["summary"]["series"][-1]["phases"] is None
    )  # sites aren't added together
