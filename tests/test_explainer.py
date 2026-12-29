"""The AI incident explainer (app/explainer). Nothing here reaches Claude:
a fake client answers, and records what it was asked."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import anthropic
import httpx
import httpx2
import pytest
from sqlmodel import Session, select

from app.api.v1.models import (
    Incident,
    IncidentExplanation,
    SSLLog,
    UptimeLog,
    User,
    Website,
)
from app.dependencies.settings import get_settings
from app.explainer.claude import Declined, Explanation, explain
from app.explainer.evidence import gather, numbered
from app.tasks.explainer import explain_incident
from app.tasks.ssl_checker import check_ssl_status_task
from app.tasks.uptime_monitor import check_website_uptime
from app.utils.network import BlockedAddressError

START = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)

ANSWER = {
    "what_happened": "The site stopped answering at 14:00.",
    "likely_cause": "The server is returning errors.",
    "cause": "server_error",
    "check_first": ["Look at the server's error log around 14:00."],
    "evidence": ["E3", "E1"],
    "confidence": "high",
    "unsure_because": "",
}


class FakeClaude:
    """Stands in for anthropic.Anthropic: answers with `reply`, or raises it."""

    def __init__(self, reply):
        self.reply = reply
        self.calls = []
        self.messages = self

    def parse(self, **request):
        self.calls.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def reply(answer=ANSWER, stop="end_turn"):
    return SimpleNamespace(
        stop_reason=stop,
        parsed_output=Explanation(**answer) if answer else None,
        usage=SimpleNamespace(input_tokens=900, output_tokens=150),
    )


def api_error(cls, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request)
    return cls("error", response=response, body=None)


EVIDENCE = numbered(["Incident (down)", "Last good check", "Failed check: HTTP 503"])


@pytest.fixture
def explainer_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test-key")


@pytest.fixture
def queued(monkeypatch):
    ids = []
    monkeypatch.setattr(
        "app.tasks.explainer.explain_incident.delay", lambda id_: ids.append(id_)
    )
    return ids


@pytest.fixture
def website(test_db: Session) -> Website:
    user = User(id=uuid4(), email="owner@example.com", password_hash="x")
    site = Website(id=uuid4(), user_id=user.id, name="Shop", url="https://shop.example")
    test_db.add_all([user, site])
    test_db.commit()
    return site


def down_incident(test_db, website, **fields) -> Incident:
    incident = Incident(
        website_id=website.id,
        kind="down",
        started_at=START,
        last_failed_at=START + timedelta(minutes=5),
        failed_checks=2,
        last_error="Answered with HTTP 503",
        last_status_code=503,
        **fields,
    )
    test_db.add(incident)
    test_db.commit()
    return incident


# --- The call ------------------------------------------------------------------


def test_asks_once_with_the_evidence_and_returns_the_answer():
    claude = FakeClaude(reply())
    answer, usage = explain(claude, "claude-haiku-5-5", "medium", EVIDENCE)

    assert answer.cause == "server_error"
    assert usage == {"input_tokens": 900, "output_tokens": 150}
    [request] = claude.calls
    assert request["model"] == "claude-haiku-5-5"
    assert request["output_config"] == {"effort": "medium"}
    assert request["output_format"] is Explanation
    assert "[E3] Failed check: HTTP 503" in request["messages"][0]["content"]
    # Haiku 5.5 refuses sampling settings and prefills.
    assert not {"temperature", "top_p", "top_k"} & request.keys()
    assert request["messages"][-1]["role"] == "user"


def test_an_answer_citing_evidence_it_was_not_given_is_refused():
    made_up = {**ANSWER, "evidence": ["E3", "E9"]}
    with pytest.raises(Declined, match="E9"):
        explain(FakeClaude(reply(made_up)), "m", "medium", EVIDENCE)


def test_an_answer_citing_nothing_is_refused():
    with pytest.raises(Declined, match="no evidence"):
        explain(FakeClaude(reply({**ANSWER, "evidence": []})), "m", "medium", EVIDENCE)


@pytest.mark.parametrize(
    "stop, reason",
    [
        ("refusal", "declined"),
        ("max_tokens", "cut off"),
        ("schema_enforcement_failed", "schema"),
    ],
)
def test_an_unfinished_answer_is_not_used(stop, reason):
    with pytest.raises(Declined, match=reason):
        explain(FakeClaude(reply(stop=stop)), "m", "medium", EVIDENCE)


# --- The evidence --------------------------------------------------------------


def test_evidence_comes_from_what_pulsecheck_recorded(test_db, website):
    for minutes in (50, 40, 30):
        test_db.add(
            UptimeLog(
                website_id=website.id,
                timestamp=START - timedelta(minutes=minutes),
                is_up=True,
                response_time=200 + minutes,
                status_code=200,
                error_message=None,
            )
        )
    for minutes in (0, 5):
        test_db.add(
            UptimeLog(
                website_id=website.id,
                timestamp=START + timedelta(minutes=minutes),
                is_up=False,
                response_time=None,
                status_code=503,
                error_message="Answered with HTTP 503",
            )
        )
    test_db.add(
        SSLLog(
            website_id=website.id, timestamp=START - timedelta(hours=9), is_valid=True
        )
    )
    incident = down_incident(test_db, website)

    lines = gather(test_db, incident)

    assert lines[0].startswith("Incident (down)")
    assert "Shop" not in lines[0]  # the user's own words stay out
    assert "Last good check before the incident: 2026-12-29 13:30:00 UTC" in lines[1]
    assert "median 240 ms, slowest 250 ms, over 3 good checks" in lines[2]
    failed = [line for line in lines if line.startswith("Failed check")]
    assert failed == [
        "Failed check: 2026-12-29 14:00:00 UTC, down, HTTP 503, "
        "error: Answered with HTTP 503",
        "Failed check: 2026-12-29 14:05:00 UTC, down, HTTP 503, "
        "error: Answered with HTTP 503",
    ]
    assert any(line.startswith("Latest certificate check") for line in lines)


def test_evidence_counts_other_sites_failing_at_the_same_time(test_db, website):
    others = [
        Website(id=uuid4(), user_id=website.user_id, name=n, url=f"https://{n}.example")
        for n in ("a", "b")
    ]
    test_db.add_all(others)
    test_db.commit()  # no relationship tells SQLAlchemy to insert sites first
    test_db.add(
        Incident(
            website_id=others[0].id,
            kind="down",
            started_at=START + timedelta(minutes=3),
            last_failed_at=START + timedelta(minutes=3),
        )
    )
    test_db.commit()

    lines = gather(test_db, down_incident(test_db, website))

    assert lines[-1] == (
        "Of the user's 2 other site(s), 1 had an incident of the same kind "
        "start within 10 minutes of this one."
    )


# --- When it runs --------------------------------------------------------------


def failing_check(website):
    def unavailable(request):
        return httpx.Response(503, stream=httpx.ByteStream(b""))

    real_client = httpx.Client

    def client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(unavailable), **kwargs)

    with patch("app.tasks.uptime_monitor.httpx.Client", side_effect=client):
        check_website_uptime.run(website.url, str(website.id), "http")


def test_a_down_incident_is_explained_on_its_second_failed_check(
    test_db, website, explainer_on, queued
):
    failing_check(website)
    assert queued == []  # one failed check is often a blip

    failing_check(website)
    [row] = test_db.exec(select(IncidentExplanation)).all()
    assert (row.status, row.model) == ("pending", "claude-haiku-5-5")
    assert queued == [row.id]

    failing_check(website)
    assert queued == [row.id]  # once is enough


def test_a_certificate_incident_is_explained_at_once(
    test_db, website, explainer_on, queued
):
    with patch(
        "app.tasks.ssl_checker.public_addresses",
        side_effect=BlockedAddressError("shop.example points to a private address"),
    ):
        check_ssl_status_task.run(website.url, str(website.id))

    [row] = test_db.exec(select(IncidentExplanation)).all()
    assert queued == [row.id]


def test_without_a_key_nothing_is_explained(test_db, website, queued):
    failing_check(website)
    failing_check(website)

    assert test_db.exec(select(IncidentExplanation)).all() == []
    assert queued == []


# --- The task ------------------------------------------------------------------


def pending(test_db, incident) -> int:
    row = IncidentExplanation(incident_id=incident.id, model="claude-haiku-5-5")
    test_db.add(row)
    test_db.commit()
    return row.id


def run_task(monkeypatch, row_id, claude):
    monkeypatch.setattr("app.tasks.explainer.make_client", lambda: claude)
    return explain_incident.run(row_id)


def test_the_task_stores_the_answer_and_what_it_was_shown(
    test_db, website, monkeypatch
):
    row_id = pending(test_db, down_incident(test_db, website))
    # With no checks recorded, the evidence is the summary and "no good check".
    answer = {**ANSWER, "evidence": ["E1", "E2"]}

    assert run_task(monkeypatch, row_id, FakeClaude(reply(answer))) == "done"

    row = test_db.get(IncidentExplanation, row_id)
    test_db.refresh(row)
    assert row.status == "done"
    assert row.result["cause"] == "server_error"
    assert row.evidence[0]["id"] == "E1"
    assert (row.input_tokens, row.output_tokens) == (900, 150)


def test_a_refusal_is_stored_with_its_reason(test_db, website, monkeypatch):
    row_id = pending(test_db, down_incident(test_db, website))

    run_task(monkeypatch, row_id, FakeClaude(reply(stop="refusal")))

    row = test_db.get(IncidentExplanation, row_id)
    test_db.refresh(row)
    assert (row.status, row.error) == ("failed", "The model declined to answer")
    assert row.result is None


def test_a_bad_key_fails_without_retrying(test_db, website, monkeypatch):
    row_id = pending(test_db, down_incident(test_db, website))
    claude = FakeClaude(api_error(anthropic.AuthenticationError, 401))

    run_task(monkeypatch, row_id, claude)

    row = test_db.get(IncidentExplanation, row_id)
    test_db.refresh(row)
    assert (row.status, row.error) == (
        "failed",
        "The request failed (AuthenticationError)",
    )


def test_a_busy_service_is_retried(test_db, website, monkeypatch):
    row_id = pending(test_db, down_incident(test_db, website))
    claude = FakeClaude(api_error(anthropic.RateLimitError, 429))

    # Called directly, Celery's retry raises the error instead of queueing.
    with pytest.raises(anthropic.RateLimitError):
        run_task(monkeypatch, row_id, claude)

    row = test_db.get(IncidentExplanation, row_id)
    test_db.refresh(row)
    assert row.status == "pending"


def test_a_finished_explanation_is_not_asked_again(test_db, website, monkeypatch):
    row_id = pending(test_db, down_incident(test_db, website))
    claude = FakeClaude(reply({**ANSWER, "evidence": ["E1"]}))
    run_task(monkeypatch, row_id, claude)

    assert run_task(monkeypatch, row_id, claude) == "nothing to do"
    assert len(claude.calls) == 1


# --- API -----------------------------------------------------------------------


def own_incident(test_db, logged_in_user) -> Incident:
    site = Website(
        id=uuid4(),
        user_id=logged_in_user["user"].id,
        name="Mine",
        url="https://m.example",
    )
    test_db.add(site)
    test_db.commit()
    return down_incident(test_db, site)


def test_an_incident_shows_its_explanation_with_the_evidence_cited(
    client, test_db, logged_in_user
):
    incident = own_incident(test_db, logged_in_user)
    test_db.add(
        IncidentExplanation(
            incident_id=incident.id,
            model="claude-haiku-5-5",
            status="done",
            evidence=EVIDENCE,
            result=ANSWER,
        )
    )
    test_db.commit()

    body = client.get("/incidents", headers=logged_in_user["headers"]).json()

    assert body["explainer_enabled"] is False
    explanation = body["data"][0]["explanation"]
    assert explanation["cause"] == "server_error"
    assert explanation["unsure_because"] is None
    assert explanation["cited"] == [
        {"id": "E3", "text": "Failed check: HTTP 503"},
        {"id": "E1", "text": "Incident (down)"},
    ]


def test_explain_again_is_refused_when_the_explainer_is_off(
    client, test_db, logged_in_user
):
    incident = own_incident(test_db, logged_in_user)
    response = client.post(
        f"/incidents/{incident.id}/explain", headers=logged_in_user["headers"]
    )
    assert response.status_code == 503


def test_explain_again_queues_one_at_a_time(
    client, test_db, logged_in_user, explainer_on, queued
):
    incident = own_incident(test_db, logged_in_user)
    path = f"/incidents/{incident.id}/explain"

    first = client.post(path, headers=logged_in_user["headers"])
    second = client.post(path, headers=logged_in_user["headers"])

    assert first.status_code == 202
    assert first.json()["status"] == "pending"
    assert second.status_code == 409
    assert len(queued) == 1


def test_no_one_can_ask_about_someone_elses_incident(
    client, test_db, logged_in_user, website, explainer_on, queued
):
    theirs = down_incident(test_db, website)
    response = client.post(
        f"/incidents/{theirs.id}/explain", headers=logged_in_user["headers"]
    )
    assert response.status_code == 404
    assert queued == []


# --- The benchmark ---------------------------------------------------------------


def test_every_benchmark_case_can_be_graded():
    from app.explainer.benchmark import load_cases
    from app.explainer.claude import Cause

    causes = {c.value for c in Cause}
    for case in load_cases():
        ids = {e["id"] for e in case.evidence}
        assert set(case.deciding) <= ids, case.id
        assert set(case.accept) <= causes, case.id
        assert case.sure in {"clear", "unclear", "either"}, case.id


def test_grading_is_strict_about_cause_citations_and_confidence():
    from app.explainer.benchmark import Case, grade

    case = Case("c", EVIDENCE, accept=["server_error"], deciding=["E3"], sure="unclear")
    sure_and_right = Explanation(**ANSWER)  # cites E3, confidence high

    g = grade(case, sure_and_right)
    assert (g.answered, g.cause, g.cited, g.calibrated) == (True, True, True, False)

    unsure_wrong = Explanation(
        **{**ANSWER, "cause": "dns", "evidence": ["E1"], "confidence": "low"}
    )
    g = grade(case, unsure_wrong)
    assert (g.cause, g.cited, g.calibrated) == (False, False, True)

    assert grade(case, None, "cut off").answered is False


def test_the_baseline_reads_the_error_and_cites_it():
    from app.explainer.benchmark import baseline

    evidence = numbered(
        [
            "Incident (down): ...",
            "Failed check: 2026-12-29 14:00:00 UTC, down, error: [Errno 111] "
            "Connection refused",
        ]
    )
    answer = baseline(evidence)
    assert (answer.cause, answer.evidence) == ("connection_refused", ["E2"])
