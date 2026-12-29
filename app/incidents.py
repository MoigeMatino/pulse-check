"""Incidents: turning a stream of checks into periods when something was wrong.

Alerts, the dashboard and (later) the AI explainer all work on incidents, not
on single checks. One outage is one incident, however many checks fail.

How a check moves an incident along:

    failed check, no incident      -> open a new one
    failed check, open incident    -> count it
    failed check, recovering one   -> reopen it (the site is flapping)
    good check, open incident      -> recovering, from now
    good check, recovering for the
      whole flapping window        -> resolved

The flapping window is how long a site must stay up before an outage counts
as over. A site that bounces up and down all afternoon is one incident, with
times_down counting the bounces, instead of a stream of alerts.

Certificates are checked once a day, so SSL incidents have no window: a valid
certificate resolves the incident at once.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlmodel import Session, select

from app.api.v1.models import Incident, IncidentKind
from app.utils.generic import as_utc

FLAPPING_WINDOW = timedelta(minutes=30)


def window_for(kind: str) -> timedelta:
    return FLAPPING_WINDOW if kind == IncidentKind.DOWN else timedelta(0)


def ended_by(incident: Incident) -> Optional[str]:
    """How a resolved incident ended. "recovery": the site came back.
    "checks_stopped": its checks were paused or switched off while it was
    failing, so we never saw it come back (the only way to be resolved
    without recovering)."""
    if incident.resolved_at is None:
        return None
    return "recovery" if incident.recovered_at is not None else "checks_stopped"


def end_unwatched(
    db: Session, website_id: UUID, kinds: list[str], now: datetime
) -> list[Incident]:
    """End the site's still-failing incidents of these kinds: their checks
    have stopped, so nothing would ever close them. No alerts: we don't know
    the site is back. Settling incidents are left alone; they did come back,
    and resolve_quiet_incidents ends them after the window. The caller
    commits."""
    failing = db.exec(
        select(Incident).where(
            Incident.website_id == website_id,
            Incident.kind.in_(kinds),
            Incident.resolved_at.is_(None),
            Incident.recovered_at.is_(None),
        )
    ).all()
    for incident in failing:
        incident.resolved_at = now
        db.add(incident)
    return failing


def state_of(incident: Incident) -> str:
    if incident.resolved_at is not None:
        return "resolved"
    if incident.recovered_at is not None:
        return "recovering"
    return "open"


def current_incident(db: Session, website_id: UUID, kind: str) -> Optional[Incident]:
    """The website's unresolved incident of this kind, if any."""
    return db.exec(
        select(Incident)
        .where(
            Incident.website_id == website_id,
            Incident.kind == kind,
            Incident.resolved_at.is_(None),
        )
        .order_by(Incident.started_at.desc())
    ).first()


def record_check(
    db: Session,
    website_id: UUID,
    kind: str,
    ok: bool,
    at: datetime,
    error: Optional[str] = None,
    status_code: Optional[int] = None,
) -> Optional[Incident]:
    """Move the website's incident along after one check. The caller commits.

    Returns the incident the check belongs to, or None when all is well.
    """
    incident = current_incident(db, website_id, kind)

    if not ok:
        if incident is None:
            incident = Incident(
                website_id=website_id,
                kind=kind,
                started_at=at,
                last_failed_at=at,
                failed_checks=0,
            )
        elif incident.recovered_at is not None:
            incident.recovered_at = None  # down again within the window
            incident.times_down += 1
        incident.failed_checks += 1
        incident.last_failed_at = at
        incident.last_error = error
        incident.last_status_code = status_code
        db.add(incident)
        return incident

    if incident is None:
        return None
    if incident.recovered_at is None:
        incident.recovered_at = at
    if as_utc(at) - as_utc(incident.recovered_at) >= window_for(kind):
        incident.resolved_at = at
    db.add(incident)
    return incident


def resolve_quiet_incidents(db: Session, now: datetime) -> list[Incident]:
    """Resolve incidents that recovered more than a window ago.

    A recovering incident is normally resolved by the next good check. This
    catches the ones whose website stopped being checked (switched off or
    deleted checks), so they don't stay "recovering" for ever. The caller
    commits.
    """
    recovering = db.exec(
        select(Incident).where(
            Incident.resolved_at.is_(None), Incident.recovered_at.is_not(None)
        )
    ).all()
    resolved = []
    for incident in recovering:
        if as_utc(now) - as_utc(incident.recovered_at) >= window_for(incident.kind):
            incident.resolved_at = now
            db.add(incident)
            resolved.append(incident)
    return resolved
