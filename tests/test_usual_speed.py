"""Each site against its own usual speed (#191)."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlmodel import Session

from app.api.v1.models import UptimeLog, User, Website
from app.dashboard import build
from app.usual_speed import bucket_usual, median, unusual

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
RANGE_START = NOW - timedelta(hours=24)  # the 24h range's first bucket
EVERY = timedelta(minutes=10)


@pytest.fixture
def site(test_db: Session) -> Website:
    user = User(id=uuid4(), email=f"owner-{uuid4()}@example.com", password_hash="x")
    website = Website(
        id=uuid4(), user_id=user.id, name="Shop", url="https://example.com"
    )
    test_db.add_all([user, website])
    test_db.commit()
    return website


def fill(test_db, site, start, end, ms, up=True):
    """A check every 10 minutes from start to end; ms(moment) is its time."""
    moment = start
    while moment < end:
        test_db.add(
            UptimeLog(
                website_id=site.id,
                timestamp=moment.replace(tzinfo=None),
                is_up=up,
                response_time=ms(moment) if up else None,
                status_code=200 if up else 503,
            )
        )
        moment += EVERY
    test_db.commit()


def week_of(test_db, site, ms):
    fill(test_db, site, RANGE_START - timedelta(days=7), RANGE_START, ms)


def shown(test_db, site):
    return build(test_db, [site], "24h", now=NOW)["sites"][0]


def at(site_shown, hour, minute=0):
    wanted = NOW.replace(hour=hour, minute=minute) - (
        timedelta(days=1) if hour >= 12 else timedelta()
    )
    return next(p for p in site_shown["series"] if p["start"] == wanted)


# --- the small rules -----------------------------------------------------------------


def test_median_is_a_measured_value():
    assert median([]) is None
    assert median([100]) == 100
    assert median([100, 300]) == 100
    assert median([100, 200, 900]) == 200


def test_a_bucket_usual_covers_the_hours_it_spans():
    usual = {h: 100 for h in range(24)} | {13: 400, 14: 500}
    start = datetime(2027, 1, 1, 13, 30, tzinfo=timezone.utc)
    assert bucket_usual(usual, start, timedelta(minutes=30)) == 400  # hour 13 only
    assert bucket_usual(usual, start.replace(minute=0), timedelta(hours=3)) == 400
    assert bucket_usual({}, start, timedelta(minutes=30)) is None


@pytest.mark.parametrize(
    "median_ms, usual_ms, flagged",
    [
        (150, 100, False),  # 1.5 times, but only 50 ms slower
        (250, 100, True),  # 2.5 times and 150 ms slower
        (70, 40, False),  # 1.75 times, 30 ms: nobody cares
        (1400, 1000, False),  # 400 ms slower, but only 1.4 times
        (None, 100, False),
        (300, None, False),
    ],
)
def test_unusual_needs_both_the_ratio_and_the_milliseconds(
    median_ms, usual_ms, flagged
):
    assert unusual(median_ms, usual_ms) is flagged


# --- the dashboard --------------------------------------------------------------------


def test_without_a_week_of_history_the_site_is_still_learning(test_db, site):
    fill(test_db, site, RANGE_START, NOW, lambda t: 100)
    s = shown(test_db, site)
    assert s["speed"] == {
        "state": "learning",
        "peak_ratio": None,
        "peak_at": None,
        "since": None,
    }
    assert all(p["ratio"] is None for p in s["series"])


def test_a_steady_site_is_usual(test_db, site):
    week_of(test_db, site, lambda t: 100)
    fill(test_db, site, RANGE_START, NOW, lambda t: 100)
    s = shown(test_db, site)
    assert s["speed"]["state"] == "usual"
    point = at(s, 9)
    assert (point["median_ms"], point["usual_ms"], point["ratio"]) == (100, 100, 1.0)


def test_a_site_slower_than_its_usual_is_named_with_when_it_began(test_db, site):
    week_of(test_db, site, lambda t: 100)
    began = NOW - timedelta(hours=2)
    fill(test_db, site, RANGE_START, NOW, lambda t: 350 if t >= began else 100)
    speed = shown(test_db, site)["speed"]
    assert speed["state"] == "unusual"
    assert speed["peak_ratio"] == 3.5
    assert speed["since"] == began
    # Each point says whether it was slower than usual, for the hover box.
    s = shown(test_db, site)
    assert at(s, 11, 30)["unusual"] is True
    assert at(s, 9)["unusual"] is False


def test_an_episode_that_is_over_has_no_since(test_db, site):
    week_of(test_db, site, lambda t: 100)
    slow = (NOW - timedelta(hours=6), NOW - timedelta(hours=5))
    fill(
        test_db,
        site,
        RANGE_START,
        NOW,
        lambda t: 400 if slow[0] <= t < slow[1] else 100,
    )
    speed = shown(test_db, site)["speed"]
    assert speed["state"] == "unusual"
    assert speed["peak_at"] == slow[0]
    assert speed["since"] is None


def test_a_site_that_is_always_slow_at_one_hour_is_not_unusual_then(test_db, site):
    def busy_at_two(t):
        return 500 if t.hour == 14 else 100

    week_of(test_db, site, busy_at_two)
    fill(test_db, site, RANGE_START, NOW, busy_at_two)
    s = shown(test_db, site)
    assert s["speed"]["state"] == "usual"
    assert at(s, 14)["usual_ms"] == 500


def test_failed_checks_are_left_out_and_thin_buckets_get_no_ratio(test_db, site):
    week_of(test_db, site, lambda t: 100)
    fill(test_db, site, RANGE_START, NOW - timedelta(hours=1), lambda t: 100)
    # The last hour: every check failed. No answers, so nothing to compare.
    fill(test_db, site, NOW - timedelta(hours=1), NOW, None, up=False)
    s = shown(test_db, site)
    assert at(s, 11, 30)["ratio"] is None
    assert s["speed"]["state"] == "usual"


def test_sites_are_compared_with_themselves_not_each_other(test_db, site):
    other = Website(
        id=uuid4(), user_id=site.user_id, name="Slow", url="https://slow.example"
    )
    test_db.add(other)
    test_db.commit()
    week_of(test_db, site, lambda t: 100)
    week_of(test_db, other, lambda t: 2000)
    fill(test_db, site, RANGE_START, NOW, lambda t: 100)
    fill(test_db, other, RANGE_START, NOW, lambda t: 2000)
    board = build(test_db, [site, other], "24h", now=NOW)
    assert {s["name"]: s["speed"]["state"] for s in board["sites"]} == {
        "Shop": "usual",
        "Slow": "usual",
    }


def test_the_week_range_uses_the_same_rule(test_db, site):
    fill(test_db, site, NOW - timedelta(days=14), NOW, lambda t: 100)
    speed = build(test_db, [site], "7d", now=NOW)["sites"][0]["speed"]
    assert speed["state"] == "usual"
