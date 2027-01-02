"""Is a site answering at its usual speed? (issue #191, decision 029)

Each site is compared with itself, not with the other sites: a site that is
always slow isn't news, and a fast site slowing down is, even while it's still
faster than the rest.

- A site's *usual*, for each hour of the day (UTC), is the median of its
  successful checks at that hour over the 7 days before the chart's range. An
  hour needs MIN_USUAL_CHECKS before it counts, about two days of history.
- Each chart bucket gets its own median, so a median is compared with a median
  (an average would sit above "usual" even on an ordinary day).
- A bucket's usual is the median of the usuals of the hours it covers: one hour
  for half-hour buckets, 3 or 12 for the longer ranges.
- A bucket is unusual when it's at least UNUSUAL_RATIO times the usual *and*
  UNUSUAL_EXTRA_MS slower: 40 ms becoming 70 ms is 1.75 times, and nobody cares.

As in dashboard.py, the database works out the medians on Postgres; SQLite (the
tests) can't, so there Python does, with the same nearest-rank rule.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Integer, cast, extract, func
from sqlmodel import Session, select

from app.api.v1.models import UptimeLog

USUAL_DAYS = 7
MIN_USUAL_CHECKS = 20
MIN_BUCKET_CHECKS = 3
UNUSUAL_RATIO = 1.5
UNUSUAL_EXTRA_MS = 100


def median(sorted_values: list[int]) -> int | None:
    """Nearest-rank median: a value that was actually measured."""
    if not sorted_values:
        return None
    return sorted_values[(len(sorted_values) + 1) // 2 - 1]


def _answered(ids: list[UUID], start: datetime, end: datetime, column=None) -> tuple:
    column = UptimeLog.response_time if column is None else column
    return (
        UptimeLog.website_id.in_(ids),
        UptimeLog.timestamp >= start,
        UptimeLog.timestamp < end,
        UptimeLog.is_up,
        column.is_not(None),
    )


def _grouped_medians(
    db: Session,
    ids: list[UUID],
    start: datetime,
    end: datetime,
    group,
    key,
    column=None,
) -> dict[UUID, dict[int, tuple[int, int]]]:
    """{site: {group: (median ms, checks)}} for the successful checks in
    [start, end). `group` is the SQL for the group on Postgres; `key(timestamp)`
    the same in Python, for SQLite. `column` is what's measured: the response
    time unless a phase's column is given (#203)."""
    column = UptimeLog.response_time if column is None else column
    found: dict[UUID, dict[int, tuple[int, int]]] = {i: {} for i in ids}
    if not ids:
        return found
    where = _answered(ids, start, end, column)
    if db.get_bind().dialect.name == "postgresql":
        label = group.label("grp")
        rows = db.exec(
            select(
                UptimeLog.website_id,
                label,
                func.percentile_disc(0.5).within_group(column),
                func.count(),
            )
            .where(*where)
            .group_by(UptimeLog.website_id, label)
        )
        for website_id, number, ms, checks in rows:
            found[website_id][int(number)] = (ms, checks)
        return found
    times: dict[tuple[UUID, int], list[int]] = {}
    for website_id, timestamp, ms in db.exec(
        select(UptimeLog.website_id, UptimeLog.timestamp, column)
        .where(*where)
        .order_by(column)
    ):
        times.setdefault((website_id, key(timestamp)), []).append(ms)
    for (website_id, number), values in times.items():
        found[website_id][number] = (median(values), len(values))
    return found


def _hour(db: Session):
    if db.get_bind().dialect.name == "sqlite":
        return cast(func.strftime("%H", UptimeLog.timestamp), Integer)
    return extract("hour", UptimeLog.timestamp)


def usual_by_hour(
    db: Session, ids: list[UUID], origin: datetime
) -> dict[UUID, dict[int, int]]:
    """{site: {hour of day: usual ms}} from the 7 days before `origin`; hours
    with too few checks are left out."""
    medians = _grouped_medians(
        db,
        ids,
        origin - timedelta(days=USUAL_DAYS),
        origin,
        _hour(db),
        lambda timestamp: timestamp.hour,
    )
    return {
        site: {h: ms for h, (ms, checks) in hours.items() if checks >= MIN_USUAL_CHECKS}
        for site, hours in medians.items()
    }


def bucket_medians(
    db: Session, ids: list[UUID], origin: datetime, until: datetime, size, bucket
) -> dict[UUID, dict[int, tuple[int, int]]]:
    """{site: {bucket number: (median ms, checks)}} across the chart's range.
    `bucket` is dashboard.bucket_number's SQL for the same buckets."""
    seconds = size.total_seconds()
    return _grouped_medians(
        db,
        ids,
        origin,
        until + timedelta(microseconds=1),  # the range includes `until`
        bucket,
        lambda timestamp: int((timestamp - origin).total_seconds() // seconds),
    )


PHASE_COLUMNS = ("connect_ms", "tls_ms", "wait_ms", "download_ms")


def add_phases(
    db: Session,
    series: dict[UUID, list[dict]],
    origin: datetime,
    until: datetime,
    size: timedelta,
    bucket,
) -> None:
    """Give every point the median of each phase of its good checks (#203):
    {"connect_ms": .., "tls_ms": .., "wait_ms": .., "download_ms": ..}, or None
    when none of its checks measured phases (before #203, or pings). Each is a
    median on its own, so together they needn't add up to median_ms."""
    ids = list(series)
    seconds = size.total_seconds()
    medians = {
        name: _grouped_medians(
            db,
            ids,
            origin,
            until + timedelta(microseconds=1),
            bucket,
            lambda timestamp: int((timestamp - origin).total_seconds() // seconds),
            getattr(UptimeLog, name),
        )
        for name in PHASE_COLUMNS
    }
    for site, points in series.items():
        for number, point in enumerate(points):
            found = {
                name: medians[name][site].get(number, (None, 0))[0]
                for name in PHASE_COLUMNS
            }
            measured = any(
                found[name] is not None for name in ("connect_ms", "wait_ms")
            )
            point["phases"] = found if measured else None


def bucket_usual(usual: dict[int, int], start: datetime, size: timedelta) -> int | None:
    """The usual for a bucket: the median of the usuals of the hours it covers."""
    hours = max(1, round(size.total_seconds() / 3600))
    values = sorted(
        usual[h] for h in {(start.hour + i) % 24 for i in range(hours)} if h in usual
    )
    return median(values)


def unusual(median_ms: int | None, usual_ms: int | None) -> bool:
    if median_ms is None or usual_ms is None:
        return False
    return (
        median_ms >= UNUSUAL_RATIO * usual_ms
        and median_ms - usual_ms >= UNUSUAL_EXTRA_MS
    )


def summary(points: list[dict]) -> dict:
    """How a site's speed compared with its usual across the range.

    state: "learning" (no usual yet), "usual" or "unusual". For "unusual": the
    slowest bucket against its usual (peak_ratio, peak_at), and `since`: when
    the current run of unusual buckets began, if the latest measured bucket is
    one of them (None if it's over)."""
    measured = [p for p in points if p["ratio"] is not None]
    if not measured:
        return {"state": "learning", "peak_ratio": None, "peak_at": None, "since": None}
    flagged = [p for p in measured if unusual(p["median_ms"], p["usual_ms"])]
    if not flagged:
        return {"state": "usual", "peak_ratio": None, "peak_at": None, "since": None}
    peak = max(flagged, key=lambda p: p["ratio"])
    since = None
    for point in reversed(measured):
        if not unusual(point["median_ms"], point["usual_ms"]):
            break
        since = point["start"]
    return {
        "state": "unusual",
        "peak_ratio": peak["ratio"],
        "peak_at": peak["start"],
        "since": since,
    }


def add_speed(
    db: Session,
    series: dict[UUID, list[dict]],
    origin: datetime,
    until: datetime,
    size: timedelta,
    bucket,
) -> dict[UUID, dict]:
    """Add median_ms, usual_ms and ratio to every point of every site's
    series, and return each site's summary()."""
    ids = list(series)
    usual = usual_by_hour(db, ids, origin)
    medians = bucket_medians(db, ids, origin, until, size, bucket)
    summaries = {}
    for site, points in series.items():
        for number, point in enumerate(points):
            ms, checks = medians[site].get(number, (None, 0))
            usual_ms = bucket_usual(usual[site], point["start"], size)
            enough = ms is not None and checks >= MIN_BUCKET_CHECKS
            point["median_ms"] = ms
            point["usual_ms"] = usual_ms
            point["ratio"] = round(ms / usual_ms, 2) if enough and usual_ms else None
            # The page highlights the same buckets this module judges (#195).
            point["unusual"] = point["ratio"] is not None and unusual(ms, usual_ms)
        summaries[site] = summary(points)
    return summaries
