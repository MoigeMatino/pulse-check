from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session, select

from app.api.v1.models import UptimeLog, User, Website
from app.api.v1.schemas import CheckList, Dashboard
from app.auth import get_current_user
from app.dashboard import build
from app.dependencies.db import get_db
from app.utils.crud import get_website_by_id
from app.utils.generic import as_utc

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=Dashboard)
def get_dashboard(
    range: Literal["24h", "7d", "30d"] = "24h",
    website_id: Optional[UUID] = Query(None, description="Only this website"),
    until: Optional[datetime] = Query(
        None, description="End the range here instead of now, to look back"
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Everything the dashboard shows, for one time range: each site's status,
    uptime, response times, certificate and open incidents, a chart series,
    and a summary. Sites that need attention come first."""
    if website_id is not None:
        website = get_website_by_id(db, website_id, current_user.id)
        if website is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Website not found")
        websites = [website]
    else:
        websites = db.exec(
            select(Website).where(Website.user_id == current_user.id)
        ).all()
    now = datetime.now(timezone.utc)
    if until is not None:
        # A time without a zone is taken as UTC; any other zone is converted.
        until = as_utc(until).astimezone(timezone.utc)
        if until > now:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "until can't be in the future"
            )
    return build(db, list(websites), range, now=until or now)


# A snapshot is one slice of a graph; the widest slice is half a day (30 days
# in 60 slices). The row cap keeps one request small whatever the sites.
SNAPSHOT_MAX_WINDOW = timedelta(hours=12)
SNAPSHOT_MAX_CHECKS = 2000


@router.get("/checks", response_model=CheckList)
def get_checks(
    start: datetime = Query(
        ..., description="From here (a time without a zone is UTC)"
    ),
    end: datetime = Query(..., description="Up to here, not including it"),
    website_id: Optional[UUID] = Query(None, description="Only this website"),
    failed: bool = Query(False, description="Only checks that failed"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The checks of your sites in [start, end), oldest first, with each
    check's answer and where its time went (#218): what a snapshot of one
    slice of a graph lists. At most 12 hours and 2000 checks; `truncated`
    says when there were more."""
    start, end = as_utc(start), as_utc(end)
    if end <= start:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "end must be after start"
        )
    if end - start > SNAPSHOT_MAX_WINDOW:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "A snapshot covers at most 12 hours"
        )
    if website_id is not None:
        if get_website_by_id(db, website_id, current_user.id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Website not found")
        ids = [website_id]
    else:
        ids = db.exec(
            select(Website.id).where(Website.user_id == current_user.id)
        ).all()
    if not ids:
        return CheckList(checks=[], truncated=False)
    query = select(UptimeLog).where(
        UptimeLog.website_id.in_(ids),
        # Stored times are UTC without a zone.
        UptimeLog.timestamp >= start.replace(tzinfo=None),
        UptimeLog.timestamp < end.replace(tzinfo=None),
    )
    if failed:
        query = query.where(UptimeLog.is_up.is_(False), UptimeLog.refused.is_(False))
    rows = db.exec(
        query.order_by(UptimeLog.timestamp, UptimeLog.id).limit(SNAPSHOT_MAX_CHECKS + 1)
    ).all()
    return CheckList(
        checks=rows[:SNAPSHOT_MAX_CHECKS], truncated=len(rows) > SNAPSHOT_MAX_CHECKS
    )
