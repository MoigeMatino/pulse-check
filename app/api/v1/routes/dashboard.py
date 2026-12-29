from datetime import datetime, timezone
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session, select

from app.api.v1.models import User, Website
from app.api.v1.schemas import Dashboard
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
