"""Everything the dashboard shows for one time range, computed in one place.

The database does the counting (decision 018). For each site and each chart
bucket it returns one row: checks, failures, average and slowest response.
A 30-day range is about 60 rows per site instead of 8,640 checks, and
Postgres works out the percentiles too.

Postgres and SQLite (the tests) differ in two places, each kept to one
function: bucket numbers (`bucket_number`) and percentiles (`percentiles`,
which SQLite can't do, so there Python does). The Postgres side was
checked against a plain-Python version on generated data; see build log 08.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import Integer, case, cast, extract, func, literal
from sqlalchemy.types import DateTime
from sqlmodel import Session, select

from app.api.v1.models import Incident, IncidentKind, UptimeLog, Website
from app.incidents import state_of
from app.utils.generic import as_utc


class Check(NamedTuple):
    timestamp: datetime
    is_up: bool
    error_message: str | None


@dataclass(frozen=True)
class TimeRange:
    span: timedelta
    bucket: timedelta  # one chart point; each range gives about 50


RANGES = {
    "24h": TimeRange(timedelta(hours=24), timedelta(minutes=30)),
    "7d": TimeRange(timedelta(days=7), timedelta(hours=3)),
    "30d": TimeRange(timedelta(days=30), timedelta(hours=12)),
}

# Sites that need attention come first, in this order.
STATUS_ORDER = ["down", "recovering", "waiting", "up", "paused"]


def naive(moment: datetime) -> datetime:
    """UTC without the zone, as the older log tables store it."""
    return as_utc(moment).replace(tzinfo=None)


def percentile(sorted_values: list[int], share: float) -> int | None:
    """Nearest-rank percentile: a value that was actually measured."""
    if not sorted_values:
        return None
    rank = max(1, math.ceil(share * len(sorted_values)))
    return sorted_values[rank - 1]


def window(range_: TimeRange, now: datetime) -> tuple[datetime, int]:
    """The first bucket's start and the number of buckets. Buckets line up on
    whole multiples of their size, so a chart doesn't shift between loads."""
    size = range_.bucket.total_seconds()
    end = math.ceil(as_utc(now).timestamp() / size) * size
    count = round(range_.span.total_seconds() / size)
    start = datetime.fromtimestamp(end - count * size, tz=timezone.utc)
    return start, count


def bucket_number(db: Session, origin: datetime, size: timedelta):
    """Which chart bucket a check falls in, worked out by the database:
    whole seconds since `origin`, divided by the bucket size, rounded down."""
    seconds = int(size.total_seconds())
    if db.get_bind().dialect.name == "sqlite":
        # strftime('%s') is whole seconds since 1970. `//` is integer division
        # (SQLAlchemy's `/` would divide exactly, making every check its own
        # bucket); it floors because no check in the range is before origin.
        since = cast(func.strftime("%s", UptimeLog.timestamp), Integer) - int(
            origin.replace(tzinfo=timezone.utc).timestamp()
        )
        return since // seconds
    since = extract("epoch", UptimeLog.timestamp - literal(origin, DateTime()))
    return func.floor(since / seconds)


def empty_series(start: datetime, count: int, size: timedelta) -> list[dict]:
    """A bucket with no checks stays empty (None), so the chart shows a gap
    rather than a made-up value."""
    return [
        {
            "start": start + i * size,
            "checks": 0,
            "failed": 0,
            "avg_ms": None,
            "max_ms": None,
        }
        for i in range(count)
    ]


def status_of(website: Website, open_down: Incident | None, last: Check | None):
    if not website.is_active:
        return "paused"
    if open_down is not None:
        return "recovering" if state_of(open_down) == "recovering" else "down"
    if last is None:
        return "waiting"
    return "up" if last.is_up else "down"


def certificate(website: Website, open_ssl: Incident | None, now: datetime):
    if open_ssl is not None:
        return {"valid": False, "days_left": None, "error": open_ssl.last_error}
    if website.ssl_expiry_date is None:
        return {"valid": None, "days_left": None, "error": None}  # not checked yet
    days = (as_utc(website.ssl_expiry_date) - as_utc(now)).days
    return {"valid": days >= 0, "days_left": days, "error": None}


def build(
    db: Session,
    websites: list[Website],
    range_name: str,
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(timezone.utc)
    range_ = RANGES[range_name]
    start, count = window(range_, now)
    origin = naive(start)
    ids = [w.id for w in websites]

    series = {i: empty_series(start, count, range_.bucket) for i in ids}
    if ids:
        bucket = bucket_number(db, origin, range_.bucket).label("bucket")
        up_time = case((UptimeLog.is_up, UptimeLog.response_time))
        rows = db.exec(
            select(
                UptimeLog.website_id,
                bucket,
                func.count(),
                func.sum(case((UptimeLog.is_up, 0), else_=1)),
                func.avg(up_time),
                func.max(up_time),
            )
            .where(UptimeLog.website_id.in_(ids), UptimeLog.timestamp >= origin)
            .group_by(UptimeLog.website_id, bucket)
        )
        for website_id, number, checks, failed, avg_ms, max_ms in rows:
            number = int(number)
            if 0 <= number < count:
                series[website_id][number].update(
                    checks=checks,
                    failed=int(failed),
                    avg_ms=round(float(avg_ms)) if avg_ms is not None else None,
                    max_ms=max_ms,
                )

    open_incidents: dict[UUID, list[Incident]] = {i: [] for i in ids}
    if ids:
        for incident in db.exec(
            select(Incident)
            .where(Incident.website_id.in_(ids), Incident.resolved_at.is_(None))
            .order_by(Incident.started_at)
        ).all():
            open_incidents[incident.website_id].append(incident)

    p50_p95 = percentiles(db, ids, origin) if ids else {}
    sites = []
    all_checks = all_failed = 0
    for website in websites:
        points = series[website.id]
        checks = sum(p["checks"] for p in points)
        failed = sum(p["failed"] for p in points)
        all_checks, all_failed = all_checks + checks, all_failed + failed
        last = _last_check(db, website.id)
        incidents = open_incidents[website.id]
        open_down = next((i for i in incidents if i.kind == IncidentKind.DOWN), None)
        open_ssl = next((i for i in incidents if i.kind == IncidentKind.SSL), None)
        sites.append(
            {
                "id": website.id,
                "name": website.name,
                "url": website.url,
                "status": status_of(website, open_down, last),
                "last_checked": as_utc(last.timestamp) if last else None,
                "last_error": None
                if last is None or last.is_up
                else last.error_message,
                "checks": checks,
                "uptime_percent": (
                    round(100 * (checks - failed) / checks, 2) if checks else None
                ),
                "response_ms_p50": p50_p95.get(website.id, (None, None))[0],
                "response_ms_p95": p50_p95.get(website.id, (None, None))[1],
                "certificate": {
                    **certificate(website, open_ssl, now),
                    "warning_days": website.warning_threshold_days,
                },
                "open_incidents": [
                    {
                        "id": i.id,
                        "kind": i.kind,
                        "state": state_of(i),
                        "started_at": as_utc(i.started_at),
                        "times_down": i.times_down,
                    }
                    for i in incidents
                ],
                "series": points,
            }
        )

    sites.sort(key=lambda s: (STATUS_ORDER.index(s["status"]), s["name"].lower()))
    counts = {status: 0 for status in STATUS_ORDER}
    for site in sites:
        counts[site["status"]] += 1
    needing_attention = sum(
        1
        for s in sites
        if s["certificate"]["valid"] is False
        or (
            s["certificate"]["days_left"] is not None
            and s["certificate"]["days_left"] <= s["certificate"]["warning_days"]
        )
    )
    return {
        "range": range_name,
        "start": start,
        "end": start + count * range_.bucket,
        "bucket_seconds": int(range_.bucket.total_seconds()),
        "generated_at": as_utc(now),
        "summary": {
            "sites": len(sites),
            "by_status": counts,
            "checks": all_checks,
            "uptime_percent": (
                round(100 * (all_checks - all_failed) / all_checks, 2)
                if all_checks
                else None
            ),
            "open_incidents": sum(len(s["open_incidents"]) for s in sites),
            "certificates_needing_attention": needing_attention,
        },
        "sites": sites,
    }


def percentiles(
    db: Session, ids: list[UUID], origin: datetime
) -> dict[UUID, tuple[int | None, int | None]]:
    """Median and 95th-percentile response time of each site's successful
    checks in the range. Both are values that were actually measured."""
    measured = (
        UptimeLog.website_id.in_(ids),
        UptimeLog.timestamp >= origin,
        UptimeLog.is_up,
        UptimeLog.response_time.is_not(None),
    )
    if db.get_bind().dialect.name == "postgresql":
        # percentile_disc is the nearest-rank rule of percentile() below.
        rows = db.exec(
            select(
                UptimeLog.website_id,
                func.percentile_disc(0.5).within_group(UptimeLog.response_time),
                func.percentile_disc(0.95).within_group(UptimeLog.response_time),
            )
            .where(*measured)
            .group_by(UptimeLog.website_id)
        )
        return {website_id: (p50, p95) for website_id, p50, p95 in rows}
    times: dict[UUID, list[int]] = {}
    for website_id, ms in db.exec(
        select(UptimeLog.website_id, UptimeLog.response_time)
        .where(*measured)
        .order_by(UptimeLog.response_time)
    ):
        times.setdefault(website_id, []).append(ms)
    return {i: (percentile(t, 0.5), percentile(t, 0.95)) for i, t in times.items()}


def _last_check(db: Session, website_id: UUID) -> Check | None:
    """The site's latest check, in or before the range (one index lookup)."""
    row = db.exec(
        select(UptimeLog.timestamp, UptimeLog.is_up, UptimeLog.error_message)
        .where(UptimeLog.website_id == website_id)
        .order_by(UptimeLog.timestamp.desc())
        .limit(1)
    ).first()
    return Check(*row) if row else None
