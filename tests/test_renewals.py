"""Has a certificate's automatic renewal stopped? (#192)"""

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlmodel import Session

from app.api.v1.models import Incident, SSLLog, User, Website
from app.dashboard import build
from app.renewals import SHOWN_RENEWALS, lifetime_limit, renewals, timeline, watch

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
DAY = timedelta(days=1)


def cert_history(
    test_db, site, start, renew_at_days_left, lifetime=90, end=NOW, issuer="R3"
):
    """Daily checks from `start` to `end`. Each certificate lasts `lifetime`
    days and is replaced when it has the next of `renew_at_days_left` days left
    (None: never renewed again). Returns the current expiry."""
    expiry = start + lifetime * DAY
    plan = list(renew_at_days_left)
    day = start
    while day < end:
        if plan and plan[0] is not None and (expiry - day).days <= plan[0]:
            plan.pop(0)
            expiry = day + lifetime * DAY
        test_db.add(
            SSLLog(
                website_id=site.id,
                timestamp=day.replace(tzinfo=None),
                valid_until=expiry.replace(tzinfo=None),
                issuer=issuer,
                is_valid=True,
            )
        )
        day += DAY
    site.ssl_expiry_date = expiry
    test_db.add(site)
    test_db.commit()
    return expiry


@pytest.fixture
def site(test_db: Session) -> Website:
    user = User(id=uuid4(), email=f"owner-{uuid4()}@example.com", password_hash="x")
    website = Website(
        id=uuid4(), user_id=user.id, name="Shop", url="https://example.com"
    )
    test_db.add_all([user, website])
    test_db.commit()
    return website


def renewal_of(test_db, site):
    return build(test_db, [site], "24h", now=NOW)["sites"][0]["certificate"]["renewal"]


# --- the rules ----------------------------------------------------------------------


def seen(expiry_day, seen_day, issuer="R3"):
    return (NOW + expiry_day * DAY, NOW + seen_day * DAY, issuer)


def test_a_renewal_is_an_expiry_later_than_every_earlier_one():
    found = renewals([seen(30, -60), seen(120, 0, "E1")])
    assert found == [{"at": NOW, "days_left": 30, "issuer": "E1"}]


def test_an_earlier_expiry_is_not_a_renewal_and_resets_nothing():
    # Two servers behind a load balancer: their certificates alternate.
    found = renewals([seen(60, -30), seen(40, -29), seen(150, 0)])
    assert [r["days_left"] for r in found] == [60]


def test_a_certificate_renewed_after_it_expired_has_negative_days_left():
    assert renewals([seen(-3, -90), seen(87, 0)])[0]["days_left"] == -3


def test_the_watch_learns_first_then_judges():
    one = [{"at": NOW, "days_left": 30, "issuer": None}]
    assert watch(one, NOW + 60 * DAY, NOW)["state"] == "learning"
    two = one * 2
    assert watch(two, NOW + 60 * DAY, NOW)["state"] == "on_track"
    assert (
        watch(two, NOW + 26 * DAY, NOW)["state"] == "on_track"
    )  # 4 days past: within margin
    late = watch(two, NOW + 25 * DAY, NOW)
    assert (late["state"], late["usual_days_left"], late["late_by_days"]) == (
        "late",
        30,
        5,
    )
    assert watch(two, None, NOW)["state"] == "unknown"
    assert (
        watch(two, NOW - DAY, NOW)["state"] == "unknown"
    )  # expired: the reminders and incident say so


# --- the dashboard -------------------------------------------------------------------


def test_regular_renewals_are_on_track(test_db, site):
    cert_history(test_db, site, NOW - 200 * DAY, [30, 30, 30])
    watched = renewal_of(test_db, site)
    assert watched["state"] == "on_track"
    assert watched["usual_days_left"] == 30
    # Renewed on days 60, 120 and 180 of 200.
    assert [r["days_left"] for r in watched["renewals"]] == [30, 30, 30]


def test_a_renewal_that_stopped_is_late(test_db, site):
    # Renewed at 30 days left twice, then nothing: now 20 days left.
    expiry = cert_history(test_db, site, NOW - 200 * DAY, [30, 30, None], end=NOW)
    days_left = (expiry - NOW).days
    watched = renewal_of(test_db, site)
    assert watched["state"] == "late", days_left
    assert watched["late_by_days"] == 30 - days_left
    summary = build(test_db, [site], "24h", now=NOW)["summary"]
    assert summary["renewals_late"] == 1


def test_a_changed_issuer_is_recorded_and_still_a_renewal(test_db, site):
    cert_history(test_db, site, NOW - 200 * DAY, [30], end=NOW - 100 * DAY)
    cert_history(test_db, site, NOW - 100 * DAY, [], end=NOW, issuer="Other CA")
    # Start of the second history is a new certificate from another issuer.
    watched = renewal_of(test_db, site)
    assert watched["renewals"][-1]["issuer"] == "Other CA"


def test_a_first_certificate_is_learning(test_db, site):
    cert_history(test_db, site, NOW - 20 * DAY, [])
    assert renewal_of(test_db, site)["state"] == "learning"


def test_checks_off_or_a_broken_certificate_is_unknown_not_late(test_db, site):
    cert_history(test_db, site, NOW - 200 * DAY, [30, 30, None])
    test_db.add(
        Incident(
            website_id=site.id,
            kind="ssl",
            started_at=NOW,
            last_failed_at=NOW,
            failed_checks=1,
        )
    )
    test_db.commit()
    assert renewal_of(test_db, site)["state"] == "unknown"

    other = Website(
        id=uuid4(), user_id=site.user_id, name="Off", url="https://off.example"
    )
    test_db.add(other)
    test_db.commit()
    cert_history(test_db, other, NOW - 200 * DAY, [30, 30, None])
    other.ssl_check_enabled = False
    test_db.add(other)
    test_db.commit()
    assert renewal_of(test_db, other)["state"] == "unknown"


# --- the timeline (#206) --------------------------------------------------------------


def test_the_timeline_has_each_certificate_from_first_seen_to_expiry():
    drawn = timeline([seen(30, -60), seen(120, 0, "E1")], NOW)
    assert drawn == [
        {"seen": NOW - 60 * DAY, "expires": NOW + 30 * DAY, "issuer": "R3"},
        {"seen": NOW, "expires": NOW + 120 * DAY, "issuer": "E1"},
    ]


def test_the_timeline_leaves_out_an_earlier_expiry_and_a_same_day_reissue():
    # A server with an older certificate behind a load balancer, and a reissue
    # with the same expiry give or take hours: neither is a certificate of its own.
    drawn = timeline([seen(30, -60), seen(10, -50), seen(30.5, -40), seen(120, 0)], NOW)
    assert [d["expires"] for d in drawn] == [NOW + 30 * DAY, NOW + 120 * DAY]


def test_the_timeline_keeps_a_year_and_at_most_the_latest_few():
    old = timeline([seen(-400, -490), seen(-300, -390), seen(60, -30)], NOW)
    assert [d["expires"] for d in old] == [NOW - 300 * DAY, NOW + 60 * DAY]
    many = [seen(-300 + 20 * i, -390 + 20 * i) for i in range(20)]
    assert len(timeline(many, NOW)) == SHOWN_RENEWALS + 1
    assert timeline(many, NOW)[-1]["expires"] == NOW + 80 * DAY
    assert timeline([], NOW) == []


def test_the_dashboard_sends_the_timeline(test_db, site):
    expiry = cert_history(test_db, site, NOW - 200 * DAY, [30, 30, 30])
    drawn = renewal_of(test_db, site)["certificates"]
    assert len(drawn) == 4  # the first certificate and three renewals
    assert drawn[-1]["expires"].replace(tzinfo=timezone.utc) == expiry
    assert drawn[0]["seen"].replace(tzinfo=timezone.utc) == NOW - 200 * DAY


def test_the_dashboard_timeline_is_empty_before_any_certificate_check(test_db, site):
    assert renewal_of(test_db, site)["certificates"] == []


# --- the facts for the Certificates page (#206) --------------------------------------


def details_of(test_db, site):
    return renewal_of(test_db, site)["details"]


def test_lifetime_limits_follow_the_ballot_dates():
    assert lifetime_limit(date(2026, 3, 14)) == (398, None)
    assert lifetime_limit(date(2026, 3, 15)) == (200, date(2026, 3, 15))
    assert lifetime_limit(date(2027, 3, 14)) == (200, date(2026, 3, 15))
    assert lifetime_limit(date(2027, 3, 15)) == (100, date(2027, 3, 15))
    assert lifetime_limit(date(2029, 3, 15)) == (47, date(2029, 3, 15))


def test_regular_renewals_give_the_lifetime_the_range_and_the_next_renewal(
    test_db, site
):
    expiry = cert_history(test_db, site, NOW - 200 * DAY, [30, 29, 31])
    facts = details_of(test_db, site)
    assert facts["lifetime_days"] == 90  # from a renewal: seen the day it was issued
    assert facts["renewals_this_year"] == 3
    assert facts["renewed_days_left"] == [29, 31]
    assert facts["next_renewal_at"].replace(tzinfo=timezone.utc) == expiry - 30 * DAY
    assert facts["issuer"] == "R3"
    # 90 days is within every limit until 2029: no heads-up.
    assert facts["shorter_limit"] is None


def test_a_long_certificate_gets_a_heads_up_about_the_next_limit(test_db, site):
    # Two 199-day certificates: the second expires on 29 April 2027, so the
    # next one is due about 30 March, after the 100-day limit starts.
    cert_history(test_db, site, NOW - 250 * DAY, [30], lifetime=199)
    facts = details_of(test_db, site)
    assert facts["lifetime_days"] == 199
    assert facts["shorter_limit"] == {"days": 100, "since": date(2027, 3, 15)}
    # Earlier in its life the next one would fall before the change: no heads-up.
    assert lifetime_limit(date(2027, 2, 8)) == (200, date(2026, 3, 15))


def test_the_issue_date_gives_the_lifetime_when_the_check_kept_it(test_db, site):
    # One certificate, seen mid-life: only its issue date says how long it lasts.
    expiry = NOW + 60 * DAY
    test_db.add(
        SSLLog(
            website_id=site.id,
            timestamp=(NOW - DAY).replace(tzinfo=None),
            valid_until=expiry.replace(tzinfo=None),
            valid_from=(expiry - 90 * DAY).replace(tzinfo=None),
            issuer="E5",
            issuer_org="Let's Encrypt",
            key="ECDSA P-256",
            names="shop.example, www.shop.example",
            tls_version="TLSv1.3",
            is_valid=True,
        )
    )
    site.ssl_expiry_date = expiry
    test_db.add(site)
    test_db.commit()
    facts = details_of(test_db, site)
    assert facts["lifetime_days"] == 90
    assert (facts["issuer_org"], facts["key"], facts["tls_version"]) == (
        "Let's Encrypt",
        "ECDSA P-256",
        "TLSv1.3",
    )
    assert facts["names"] == ["shop.example", "www.shop.example"]
    assert facts["next_renewal_at"] is None  # still learning when it renews


def test_the_details_come_from_the_latest_valid_check(test_db, site):
    older = dict(
        website_id=site.id, valid_until=NOW.replace(tzinfo=None), is_valid=True
    )
    test_db.add(
        SSLLog(timestamp=(NOW - 3 * DAY).replace(tzinfo=None), key="RSA 2048", **older)
    )
    test_db.add(
        SSLLog(
            timestamp=(NOW - 2 * DAY).replace(tzinfo=None), key="ECDSA P-256", **older
        )
    )
    # A failed check later on knows nothing about the certificate.
    test_db.add(
        SSLLog(
            website_id=site.id,
            timestamp=(NOW - DAY).replace(tzinfo=None),
            is_valid=False,
        )
    )
    test_db.commit()
    assert details_of(test_db, site)["key"] == "ECDSA P-256"


def test_time_without_a_valid_certificate_counts_the_last_year_only(test_db, site):
    def incident(start_days_ago, hours, **ended):
        start = NOW - start_days_ago * DAY
        test_db.add(
            Incident(
                website_id=site.id,
                kind="ssl",
                started_at=start,
                last_failed_at=start,
                recovered_at=start + hours * timedelta(hours=1) if hours else None,
                resolved_at=start + hours * timedelta(hours=1) if hours else None,
            )
        )

    incident(500, 5)  # over a year ago: left out
    incident(365 + 1, 48)  # began before the year, ended inside it: 24 hours count
    incident(100, 3)
    incident(1, 0)  # still open: until now
    test_db.add(
        Incident(website_id=site.id, kind="down", started_at=NOW, last_failed_at=NOW)
    )
    test_db.commit()
    facts = details_of(test_db, site)
    assert facts["invalid_times"] == 3
    assert facts["invalid_seconds"] == (24 + 3 + 24) * 3600
