from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session, select

from app.api.v1.models import Incident, IncidentExplanation, Notification, User, Website
from app.api.v1.schemas import (
    AlertRead,
    EvidenceRead,
    ExplanationRead,
    IncidentList,
    IncidentRead,
)
from app.auth import get_current_user
from app.dependencies.db import get_db
from app.explainer import enabled as explainer_enabled
from app.explainer import latest_explanation, request_explanation
from app.incidents import ended_by, state_of
from app.tasks import explainer
from app.utils.crud import get_website_by_id
from app.utils.generic import as_utc

router = APIRouter(tags=["incidents"])


def to_read(incident: Incident, website: Website, db: Session) -> IncidentRead:
    # Until it came back, or until its checks stopped, or until now.
    until = incident.recovered_at or incident.resolved_at or datetime.now(timezone.utc)
    alerts = db.exec(
        select(Notification)
        .where(Notification.incident_id == incident.id)
        .order_by(Notification.created_at)
    ).all()
    return IncidentRead(
        **incident.model_dump(),
        alerts=[AlertRead(**a.model_dump()) for a in alerts],
        explanation=explanation_read(latest_explanation(db, incident.id)),
        website_name=website.name,
        website_url=website.url,
        state=state_of(incident),
        ended_by=ended_by(incident),
        duration_seconds=int(
            (as_utc(until) - as_utc(incident.started_at)).total_seconds()
        ),
    )


def explanation_read(row: Optional[IncidentExplanation]) -> Optional[ExplanationRead]:
    if row is None:
        return None
    answer = row.result or {}
    texts = {e["id"]: e["text"] for e in row.evidence}
    return ExplanationRead(
        status=row.status,
        created_at=row.created_at,
        model=row.model,
        error=row.error,
        what_happened=answer.get("what_happened"),
        likely_cause=answer.get("likely_cause"),
        cause=answer.get("cause"),
        check_first=answer.get("check_first", []),
        confidence=answer.get("confidence"),
        unsure_because=answer.get("unsure_because") or None,
        cited=[
            EvidenceRead(id=i, text=texts[i])
            for i in answer.get("evidence", [])
            if i in texts
        ],
    )


def newest_first(statement, active_only: bool, limit: int):
    if active_only:
        statement = statement.where(Incident.resolved_at.is_(None))
    # Unresolved first, then the most recent.
    return statement.order_by(
        Incident.resolved_at.is_not(None), Incident.started_at.desc()
    ).limit(limit)


@router.get("/incidents", response_model=IncidentList)
def list_incidents(
    active_only: bool = Query(False, description="Only open and recovering ones"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IncidentList:
    """Incidents across all your websites, unresolved first."""
    statement = (
        select(Incident, Website)
        .join(Website, Website.id == Incident.website_id)
        .where(Website.user_id == current_user.id)
    )
    rows = db.exec(newest_first(statement, active_only, limit)).all()
    return IncidentList(
        data=[to_read(incident, site, db) for incident, site in rows],
        explainer_enabled=explainer_enabled(),
    )


@router.get("/websites/{website_id}/incidents", response_model=IncidentList)
def list_website_incidents(
    website_id: UUID,
    active_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IncidentList:
    """One website's incidents, unresolved first."""
    website: Optional[Website] = get_website_by_id(db, website_id, current_user.id)
    if not website:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found"
        )
    statement = select(Incident).where(Incident.website_id == website_id)
    incidents = db.exec(newest_first(statement, active_only, limit)).all()
    return IncidentList(
        data=[to_read(incident, website, db) for incident in incidents],
        explainer_enabled=explainer_enabled(),
    )


@router.post(
    "/incidents/{incident_id}/explain",
    response_model=ExplanationRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def explain_again(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ExplanationRead:
    """Ask the AI explainer (again) about one of your incidents. The answer
    is written in the background; read it from the incident."""
    row = db.exec(
        select(Incident)
        .join(Website, Website.id == Incident.website_id)
        .where(Incident.id == incident_id, Website.user_id == current_user.id)
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        )
    if not explainer_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The explainer is off on this server",
        )
    explanation_id = request_explanation(db, row)
    if explanation_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An explanation is already being written",
        )
    db.commit()
    explainer.queue(explanation_id)
    return explanation_read(db.get(IncidentExplanation, explanation_id))
