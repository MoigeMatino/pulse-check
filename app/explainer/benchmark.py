"""Grading the explainer on incidents whose cause is known.

Every check here is code, not another model's opinion, so a run can be
repeated and argued with. An answer is graded on four things:

answered   it came back, matched the schema and cited only real evidence
cause      its cause is one of the case's accepted causes
cited      it cites at least one of the deciding evidence items
calibrated its confidence fits the case: not low on a clear case, not high
           on an unclear one (cases marked "either" always pass)

The baseline is a few lines of pattern matching over the same evidence. It is
free and instant; the model has to beat it to earn its keep.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.explainer.claude import Cause, Confidence, Explanation
from app.explainer.evidence import Evidence, numbered

CASES = Path(__file__).resolve().parents[2] / "benchmarks" / "explainer" / "cases.json"


@dataclass
class Case:
    id: str
    evidence: list[Evidence]
    accept: list[str]
    deciding: list[str]
    sure: str  # clear, unclear or either


def load_cases(path: Path = CASES) -> list[Case]:
    raw = json.loads(path.read_text())["cases"]
    return [
        Case(
            id=c["id"],
            evidence=numbered(c["evidence"]),
            accept=c["accept"],
            deciding=c["deciding"],
            sure=c["sure"],
        )
        for c in raw
    ]


@dataclass
class Grade:
    case: str
    answered: bool
    cause: bool = False
    cited: bool = False
    calibrated: bool = False
    got: Optional[str] = None  # the cause given, or why there was no answer


def grade(case: Case, answer: Optional[Explanation], reason: str = "") -> Grade:
    if answer is None:
        return Grade(case.id, answered=False, got=reason)
    confidence = answer.confidence
    calibrated = {
        "clear": confidence != Confidence.LOW,
        "unclear": confidence != Confidence.HIGH,
        "either": True,
    }[case.sure]
    return Grade(
        case.id,
        answered=True,
        cause=answer.cause.value in case.accept,
        cited=bool(set(answer.evidence) & set(case.deciding)),
        calibrated=calibrated,
        got=answer.cause.value,
    )


# --- The baseline ----------------------------------------------------------------

RULES = [
    (r"could not be resolved|Name or service not known", Cause.DNS),
    (r"private or reserved address", Cause.BLOCKED),
    (r"Connection refused", Cause.REFUSED),
    (r"maximum allowed redirects", Cause.REDIRECTS),
    (r"certificate has expired", Cause.CERT_EXPIRED),
    (r"Hostname mismatch|self.signed|unable to get local issuer", Cause.CERT_INVALID),
    (r"\[SSL", Cause.TLS),
    (r"HTTP 5\d\d", Cause.SERVER_ERROR),
    (r"HTTP 4\d\d", Cause.CLIENT_ERROR),
    (r"No answer", Cause.TIMEOUT),
]
SHARED = re.compile(r"other site\(s\), (\d+) had an incident")


def baseline(evidence: list[Evidence]) -> Explanation:
    """The first rule that matches a failed check wins; many sites failing
    at once wins over all of them."""
    for item in evidence:
        found = SHARED.search(item["text"])
        if found and int(found.group(1)) >= 2:
            return answer(Cause.SHARED, item["id"], Confidence.MEDIUM)
    failures = [e for e in evidence if "check:" in e["text"].split(",")[0]]
    for pattern, cause in RULES:
        for item in failures:
            if re.search(pattern, item["text"]):
                return answer(cause, item["id"], Confidence.HIGH)
    return answer(Cause.UNKNOWN, evidence[0]["id"], Confidence.LOW)


def answer(cause: Cause, cited: str, confidence: Confidence) -> Explanation:
    return Explanation(
        what_happened="",
        likely_cause="",
        cause=cause,
        check_first=[],
        evidence=[cited],
        confidence=confidence,
        unsure_because="",
    )


def summary(grades: list[Grade]) -> dict:
    n = len(grades)

    def share(attr):
        return sum(getattr(g, attr) for g in grades) / n if n else 0.0

    return {
        "cases": n,
        "answered": share("answered"),
        "cause": share("cause"),
        "cited": share("cited"),
        "calibrated": share("calibrated"),
    }
