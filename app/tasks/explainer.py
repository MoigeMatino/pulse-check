"""The Celery task that explains one incident with one call to Claude."""

import logging

import anthropic

from app.api.v1.models import Incident, IncidentExplanation
from app.core.worker import celery_app
from app.dependencies.db import SessionLocal
from app.dependencies.settings import get_settings
from app.explainer.claude import RETRYABLE, Declined, explain
from app.explainer.evidence import gather, numbered

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 60
RETRY_DELAY = 60  # then 120, 240: a busy service needs a minute, not seconds


def make_client() -> anthropic.Anthropic:
    """Tests replace this with a fake; nothing in the tests reaches Claude."""
    return anthropic.Anthropic(
        api_key=get_settings().anthropic_api_key, timeout=TIMEOUT_SECONDS
    )


def queue(explanation_id: int | None) -> None:
    """Queue the explanation, after the caller has committed it."""
    if explanation_id is not None:
        explain_incident.delay(explanation_id)


@celery_app.task(bind=True, max_retries=3)
def explain_incident(self, explanation_id: int) -> str:
    """Gather the evidence, ask once, and store the answer or the reason
    there is none. Retries later only when Claude was busy or unreachable."""
    settings = get_settings()
    with SessionLocal() as db:
        row = db.get(IncidentExplanation, explanation_id)
        if row is None or row.status != "pending":
            return "nothing to do"
        incident = db.get(Incident, row.incident_id)
        row.evidence = numbered(gather(db, incident))
        db.add(row)
        db.commit()
        evidence, model = row.evidence, row.model

    try:
        result, usage = explain(
            make_client(), model, settings.explainer_effort, evidence
        )
    except RETRYABLE as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=RETRY_DELAY * 2**self.request.retries)
        return finish(explanation_id, error="Claude was busy or unreachable")
    except Declined as exc:
        return finish(explanation_id, error=str(exc))
    except anthropic.APIError as exc:
        # Bad key, bad request, unknown model: trying again won't help.
        logger.error(f"Explaining incident failed: {type(exc).__name__}")
        return finish(
            explanation_id, error=f"The request failed ({type(exc).__name__})"
        )
    return finish(explanation_id, result=result.model_dump(mode="json"), usage=usage)


def finish(explanation_id: int, result=None, usage=None, error=None) -> str:
    with SessionLocal() as db:
        row = db.get(IncidentExplanation, explanation_id)
        row.status = "failed" if error else "done"
        row.result = result
        row.error = error
        row.input_tokens = (usage or {}).get("input_tokens")
        row.output_tokens = (usage or {}).get("output_tokens")
        db.add(row)
        db.commit()
    return "failed" if error else "done"
