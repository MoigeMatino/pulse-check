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
from app.renewals import renewal_watch
from app.usual_speed import add_phases, add_speed
from app.utils.generic import as_utc


class Check(NamedTuple):
    timestamp: datetime
    is_up: bool
    error_message: str | None
    refused: bool = False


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
STATUS_ORDER = ["down", "recovering", "refusing", "waiting", "up", "paused"]


def naive(moment: datetime) -> datetime:
    """UTC without the zone, as the older log tables store it. A time in another
    zone is converted first, not just stripped."""
    return as_utc(moment).astimezone(timezone.utc).replace(tzinfo=None)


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
    if last.refused:
        return "refusing"
    return "up" if last.is_up else "down"


def certificate(website: Website, open_ssl: Incident | None, now: datetime):
    checking = {"check_enabled": bool(website.ssl_check_enabled)}
    if open_ssl is not None:
        return {
            "valid": False,
            "days_left": None,
            "error": open_ssl.last_error,
        } | checking
    if website.ssl_expiry_date is None:  # not checked yet
        return {"valid": None, "days_left": None, "error": None} | checking
    days = (as_utc(website.ssl_expiry_date) - as_utc(now)).days
    return {"valid": days >= 0, "days_left": days, "error": None} | checking


def build(
    db: Session,
    websites: list[Website],
    range_name: str,
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(timezone.utc)  # a past moment shows a past range
    range_ = RANGES[range_name]
    start, count = window(range_, now)
    origin, until = naive(start), naive(now)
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
            .where(
                UptimeLog.website_id.in_(ids),
                UptimeLog.timestamp >= origin,
                UptimeLog.timestamp <= until,
                # A refused check says nothing either way: not in uptime.
                UptimeLog.refused.is_(False),
            )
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

    # Each site against its own usual (issue #191): adds median_ms, usual_ms
    # and ratio to every point, and a summary per site.
    speed = add_speed(db, series, origin, until, range_.bucket, bucket) if ids else {}
    if ids:  # where each bucket's time went (#203)
        add_phases(db, series, origin, until, range_.bucket, bucket)

    open_incidents: dict[UUID, list[Incident]] = {i: [] for i in ids}
    if ids:
        for incident in db.exec(
            select(Incident)
            .where(Incident.website_id.in_(ids), Incident.resolved_at.is_(None))
            .order_by(Incident.started_at)
        ).all():
            open_incidents[incident.website_id].append(incident)

    p50_p95 = percentiles(db, ids, origin, until) if ids else {}
    renewal = renewal_watch(db, websites, now)  # issue #192
    sites = []
    all_checks = all_failed = 0
    for website in websites:
        points = series[website.id]
        checks = sum(p["checks"] for p in points)
        failed = sum(p["failed"] for p in points)
        all_checks, all_failed = all_checks + checks, all_failed + failed
        recent = _recent_checks(db, website.id, until)
        last = recent[0] if recent else None
        incidents = open_incidents[website.id]
        open_down = next((i for i in incidents if i.kind == IncidentKind.DOWN), None)
        open_ssl = next((i for i in incidents if i.kind == IncidentKind.SSL), None)
        status = status_of(website, open_down, last)
        sites.append(
            {
                "id": website.id,
                "name": website.name,
                "url": website.url,
                "status": status,
                "status_since": _status_since(db, website, status, open_down, last),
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
                    # An invalid certificate isn't renewing late: it's broken,
                    # and its own incident says so.
                    "renewal": renewal[website.id]
                    if open_ssl is None
                    else {
                        **renewal[website.id],
                        "state": "unknown",
                        "late_by_days": None,
                    },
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
                "speed": speed[website.id],
                # Oldest first: True for a good check, False for a failed one;
                # refused checks are left out, as in uptime.
                "recent_checks": [c.is_up for c in reversed(recent) if not c.refused],
            }
        )

    sites.sort(key=lambda s: (STATUS_ORDER.index(s["status"]), s["name"].lower()))
    counts = {status: 0 for status in STATUS_ORDER}
    for site in sites:
        counts[site["status"]] += 1
    needing_attention = sum(
        1
        for s in sites
        # With checks off, what we know about the certificate is stale.
        if s["certificate"]["check_enabled"]
        and (
            s["certificate"]["valid"] is False
            or (
                s["certificate"]["days_left"] is not None
                and s["certificate"]["days_left"] <= s["certificate"]["warning_days"]
            )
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
            "renewals_late": sum(
                1 for s in sites if s["certificate"]["renewal"]["state"] == "late"
            ),
            "series": combined_series(
                [s["series"] for s in sites], start, count, range_.bucket
            ),
        },
        "sites": sites,
    }


def combined_series(
    all_points: list[list[dict]], start: datetime, count: int, size: timedelta
) -> list[dict]:
    """All sites together, bucket by bucket: checks and failures added up, the
    average weighted by each site's successful checks, the slowest kept."""
    combined = empty_series(start, count, size)
    for points in all_points:
        for total, point in zip(combined, points):
            ok = point["checks"] - point["failed"]
            if point["avg_ms"] is not None and ok:
                weight = total.pop("_ok", 0)
                mean = total["avg_ms"] or 0
                total["avg_ms"] = (mean * weight + point["avg_ms"] * ok) / (weight + ok)
                total["_ok"] = weight + ok
            if point["max_ms"] is not None:
                total["max_ms"] = max(total["max_ms"] or 0, point["max_ms"])
            total["checks"] += point["checks"]
            total["failed"] += point["failed"]
    for total in combined:
        total.pop("_ok", None)
        if total["avg_ms"] is not None:
            total["avg_ms"] = round(total["avg_ms"])
    return combined


def percentiles(
    db: Session, ids: list[UUID], origin: datetime, until: datetime
) -> dict[UUID, tuple[int | None, int | None]]:
    """Median and 95th-percentile response time of each site's successful
    checks in the range. Both are values that were actually measured."""
    measured = (
        UptimeLog.website_id.in_(ids),
        UptimeLog.timestamp >= origin,
        UptimeLog.timestamp <= until,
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


RECENT_CHECKS = 48  # the dashboard's dot grid: four hours at one check a minute


def _recent_checks(db: Session, website_id: UUID, until: datetime) -> list[Check]:
    """The site's latest checks up to `until`, newest first, in or before the
    range (one index read)."""
    rows = db.exec(
        select(
            UptimeLog.timestamp,
            UptimeLog.is_up,
            UptimeLog.error_message,
            UptimeLog.refused,
        )
        .where(UptimeLog.website_id == website_id, UptimeLog.timestamp <= until)
        .order_by(UptimeLog.timestamp.desc())
        .limit(RECENT_CHECKS)
    ).all()
    return [Check(*row) for row in rows]


def _status_since(
    db: Session,
    website: Website,
    status: str,
    open_down: Incident | None,
    last: Check | None,
) -> datetime | None:
    """When the current status began: "down for 12 minutes", "up for 14 days"."""
    if status == "paused":
        return None  # pausing isn't recorded with a time
    if status == "waiting":
        return as_utc(website.created_at)
    if open_down is not None:
        moment = (
            open_down.recovered_at if status == "recovering" else open_down.started_at
        )
        return as_utc(moment)
    if status == "down":  # failed, but no incident yet (e.g. right after a migration)
        return as_utc(last.timestamp)
    if status == "refusing":  # since the first refusal after the last real answer
        answered = db.exec(
            select(func.max(UptimeLog.timestamp)).where(
                UptimeLog.website_id == website.id, UptimeLog.refused.is_(False)
            )
        ).one()
        first_refusal = select(func.min(UptimeLog.timestamp)).where(
            UptimeLog.website_id == website.id, UptimeLog.refused.is_(True)
        )
        if answered is not None:
            first_refusal = first_refusal.where(UptimeLog.timestamp > answered)
        return as_utc(db.exec(first_refusal).one())
    recovered = db.exec(
        select(Incident.recovered_at)
        .where(
            Incident.website_id == website.id,
            Incident.kind == IncidentKind.DOWN,
            Incident.recovered_at.is_not(None),
            Incident.recovered_at <= last.timestamp,
        )
        .order_by(Incident.recovered_at.desc())
        .limit(1)
    ).first()
    if recovered is not None:
        return as_utc(recovered)
    first = db.exec(
        select(func.min(UptimeLog.timestamp)).where(UptimeLog.website_id == website.id)
    ).one()
    return as_utc(first)
