"""Has a certificate's automatic renewal stopped? (issue #192, decision 030)

PulseCheck checks each certificate daily and keeps its expiry date. A renewal
shows up as the expiry date jumping forward, so the history says when each site
usually renews: most automatic renewals run at a steady point (certbot, for
instance, at 30 days left). When a certificate passes that point by
LATE_MARGIN_DAYS without renewing, the renewal has probably broken, weeks before
the 30/7/1-day expiry reminders would matter.

- A renewal: a certificate first seen with an expiry later than every earlier
  one. An earlier expiry (a rollback, or servers behind a load balancer with
  different certificates) isn't a renewal and doesn't reset anything.
- The usual point needs MIN_RENEWALS renewals; until then the site is learning.
- The database does the grouping: one row per certificate (expiry date), with
  the first time it was seen, not one per daily check.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func
from sqlmodel import Session, select

from app.api.v1.models import SSLLog
from app.usual_speed import median
from app.utils.generic import as_utc

MIN_RENEWALS = 2
LATE_MARGIN_DAYS = 5
SHOWN_RENEWALS = 10  # the latest, for the site's page
TIMELINE_DAYS = 365  # certificates that expired longer ago than this aren't drawn


def certificates_seen(db: Session, ids: list[UUID]) -> dict[UUID, list[tuple]]:
    """{site: [(expiry, first seen, issuer), ...]} in the order they were first
    seen: one row per certificate."""
    found: dict[UUID, list[tuple]] = {i: [] for i in ids}
    if not ids:
        return found
    first_seen = func.min(SSLLog.timestamp)
    rows = db.exec(
        select(
            SSLLog.website_id, SSLLog.valid_until, first_seen, func.max(SSLLog.issuer)
        )
        .where(
            SSLLog.website_id.in_(ids),
            SSLLog.is_valid,
            SSLLog.valid_until.is_not(None),
        )
        .group_by(SSLLog.website_id, SSLLog.valid_until)
        .order_by(first_seen)
    )
    for website_id, expiry, seen, issuer in rows:
        found[website_id].append((as_utc(expiry), as_utc(seen), issuer))
    return found


def round_days(span: timedelta) -> int:
    """To the nearest day: a certificate replaced at 00:01 with 29 days and
    23 hours left was renewed "at 30 days", which is how renewal tools put it."""
    return round(span.total_seconds() / 86400)


def renewals(certificates: list[tuple]) -> list[dict]:
    """Each renewal: when the new certificate was first seen, how many days the
    old one had left then (negative if it had already expired), and the new
    certificate's issuer."""
    found = []
    latest = None
    for expiry, seen, issuer in certificates:
        if latest is not None and expiry - latest > timedelta(days=1):
            found.append(
                {"at": seen, "days_left": round_days(latest - seen), "issuer": issuer}
            )
        if latest is None or expiry > latest:
            latest = expiry
    return found


def timeline(certificates: list[tuple], now: datetime) -> list[dict]:
    """The certificates a site has had, for the Certificates page's timeline
    (#206): each one that renewed (the first, then every later expiry, as in
    renewals()), from when it was first seen to when it expires. Only those
    that expired within TIMELINE_DAYS, at most SHOWN_RENEWALS + 1, oldest first."""
    chain = []
    for expiry, seen, issuer in certificates:
        if not chain or expiry - chain[-1]["expires"] > timedelta(days=1):
            chain.append({"seen": seen, "expires": expiry, "issuer": issuer})
    cutoff = as_utc(now) - timedelta(days=TIMELINE_DAYS)
    recent = [c for c in chain if as_utc(c["expires"]) >= cutoff]
    shown = SHOWN_RENEWALS + 1
    return recent[-shown:]


def watch(history: list[dict], expiry: datetime | None, now: datetime) -> dict:
    """Is the current certificate renewing on time?

    state: "learning" (fewer than MIN_RENEWALS renewals seen), "on_track",
    "late" (LATE_MARGIN_DAYS or more past its usual renewal point), or
    "unknown" (no valid certificate to judge)."""
    usual = median(sorted(r["days_left"] for r in history))
    shown = history[-SHOWN_RENEWALS:]
    base = {"usual_days_left": None, "late_by_days": None, "renewals": shown}
    if expiry is None:
        return {"state": "unknown", **base}
    if len(history) < MIN_RENEWALS:
        return {"state": "learning", **base}
    days_left = (as_utc(expiry) - as_utc(now)).days
    late_by = usual - days_left
    if days_left < 0:
        return {"state": "unknown", **base, "usual_days_left": usual}
    return {
        "state": "late" if late_by >= LATE_MARGIN_DAYS else "on_track",
        "usual_days_left": usual,
        "late_by_days": late_by if late_by >= LATE_MARGIN_DAYS else None,
        "renewals": shown,
    }


def renewal_watch(db: Session, websites: list, now: datetime) -> dict[UUID, dict]:
    """watch() for every site. A site whose certificate is invalid, or whose
    certificate checks are off, is "unknown": what we know is stale."""
    seen = certificates_seen(db, [w.id for w in websites])
    result = {}
    for website in websites:
        history = renewals(seen[website.id])
        expiry = website.ssl_expiry_date if website.ssl_check_enabled else None
        result[website.id] = {
            **watch(history, expiry, now),
            "certificates": timeline(seen[website.id], now),
        }
    return result
