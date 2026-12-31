"""The AI incident explainer: what happened, the likely cause, what to check.

When an incident has enough to go on, a pending explanation is added and a
Celery task (app/tasks/explainer.py) gathers the evidence and asks Claude
once. It is off unless ANTHROPIC_API_KEY is set.

When it runs:
- a down incident, on its second failed check: one failed check is often a
  blip, and most blips clear before a second check;
- a certificate incident, at once: certificates are checked once a day;
- when the user asks again, from the incident's page.
"""

from typing import Optional

from sqlmodel import Session, select

from app.api.v1.models import Incident, IncidentExplanation, IncidentKind
from app.dependencies.settings import get_settings

FAILED_CHECKS_BEFORE_EXPLAINING = {IncidentKind.DOWN: 2, IncidentKind.SSL: 1}


def enabled() -> bool:
    return bool(get_settings().anthropic_api_key)


def latest_explanation(db: Session, incident_id: int) -> Optional[IncidentExplanation]:
    return db.exec(
        select(IncidentExplanation)
        .where(IncidentExplanation.incident_id == incident_id)
        .order_by(IncidentExplanation.created_at.desc(), IncidentExplanation.id.desc())
    ).first()


def wants_explanation(db: Session, incident: Incident, ok: bool) -> bool:
    """True after the failed check that should start the first explanation."""
    if ok or incident.failed_checks != FAILED_CHECKS_BEFORE_EXPLAINING[incident.kind]:
        return False
    return latest_explanation(db, incident.id) is None


def request_explanation(db: Session, incident: Incident) -> Optional[int]:
    """Add a pending explanation and return its id for the caller to queue
    after it commits. None when the explainer is off or one is pending."""
    if not enabled():
        return None
    latest = latest_explanation(db, incident.id)
    if latest is not None and latest.status == "pending":
        return None
    explanation = IncidentExplanation(
        incident_id=incident.id, model=get_settings().explainer_model
    )
    db.add(explanation)
    db.flush()
    return explanation.id
