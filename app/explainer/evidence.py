"""The evidence an incident explanation may use, gathered from the database.

The explainer sees nothing else: no web search, no new checks, no guesses
about the site. Each item gets an id (E1, E2...) so the explanation can cite
it, and a citation to an id that was not given is caught (see claude.py).

Everything here is something PulseCheck itself recorded. Error texts come
from the checker (httpx, the TLS library), not from the website's pages, and
the website's own name is left out: it is the user's free text.
"""

from datetime import datetime, timedelta, timezone
from statistics import median
from typing import TypedDict

from sqlmodel import Session, select

from app.api.v1.models import Incident, IncidentKind, SSLLog, UptimeLog, Website
from app.utils.generic import as_utc

FAILED_CHECKS_SHOWN = 6  # the first few and the latest are enough to see a pattern
BEFORE = timedelta(hours=1)  # how far back "normal" response times are read
AT_THE_SAME_TIME = timedelta(minutes=10)


class Evidence(TypedDict):
    id: str
    text: str


def naive(moment: datetime) -> datetime:
    """The older log tables store UTC times without a zone."""
    return as_utc(moment).astimezone(timezone.utc).replace(tzinfo=None)


def when(moment: datetime) -> str:
    return as_utc(moment).strftime("%Y-%m-%d %H:%M:%S UTC")


def describe_check(log: UptimeLog) -> str:
    parts = [when(log.timestamp), "up" if log.is_up else "down"]
    if log.status_code is not None:
        parts.append(f"HTTP {log.status_code}")
    if log.response_time is not None:
        parts.append(f"{log.response_time} ms")
    if log.error_message:
        parts.append(f"error: {log.error_message}")
    return ", ".join(parts)


def describe_certificate(log: SSLLog) -> str:
    parts = [when(log.timestamp), "valid" if log.is_valid else "not valid"]
    if log.valid_until:
        parts.append(f"valid until {when(log.valid_until)}")
    if log.issuer:
        parts.append(f"issuer {log.issuer}")
    if log.error:
        parts.append(f"error: {log.error}")
    return ", ".join(parts)


def gather(db: Session, incident: Incident) -> list[str]:
    """The evidence lines for one incident, in the order the model sees them."""
    website = db.get(Website, incident.website_id)
    lines = [summary(incident, website)]
    if incident.kind == IncidentKind.DOWN:
        lines += uptime_evidence(db, incident)
    lines += certificate_evidence(db, incident)
    lines += same_time_evidence(db, incident, website)
    return lines


def numbered(lines: list[str]) -> list[Evidence]:
    return [{"id": f"E{i}", "text": line} for i, line in enumerate(lines, start=1)]


def summary(incident: Incident, website: Website) -> str:
    what = (
        "the site did not answer, or answered with an error"
        if incident.kind == IncidentKind.DOWN
        else "the certificate check failed"
    )
    text = (
        f"Incident ({incident.kind}): {what}. Address: {website.url}. "
        f"Started {when(incident.started_at)}; {incident.failed_checks} failed "
        f"check(s) so far; went down {incident.times_down} time(s) in this incident."
    )
    if website.check_type == "ping":
        text += " Checked by ping, so there is no HTTP status."
    return text


def uptime_evidence(db: Session, incident: Incident) -> list[str]:
    start = naive(incident.started_at)
    lines = []

    last_good = db.exec(
        select(UptimeLog)
        .where(
            UptimeLog.website_id == incident.website_id,
            UptimeLog.is_up,
            UptimeLog.timestamp < start,
        )
        .order_by(UptimeLog.timestamp.desc())
    ).first()
    if last_good:
        lines.append(
            f"Last good check before the incident: {describe_check(last_good)}"
        )
    else:
        lines.append("No good check was recorded before the incident.")

    before = db.exec(
        select(UptimeLog.response_time).where(
            UptimeLog.website_id == incident.website_id,
            UptimeLog.is_up,
            UptimeLog.timestamp >= start - BEFORE,
            UptimeLog.timestamp < start,
            UptimeLog.response_time.is_not(None),
        )
    ).all()
    if before:
        lines.append(
            f"Response times in the hour before: median {int(median(before))} ms, "
            f"slowest {max(before)} ms, over {len(before)} good checks."
        )

    since = db.exec(
        select(UptimeLog)
        .where(
            UptimeLog.website_id == incident.website_id,
            UptimeLog.timestamp >= start,
        )
        .order_by(UptimeLog.timestamp)
    ).all()
    failed = [log for log in since if not log.is_up and not log.refused]
    refused = [log for log in since if log.refused]
    if refused:
        codes = sorted({log.status_code for log in refused if log.status_code})
        lines.append(
            f"{len(refused)} check(s) since the start were refused "
            f"(HTTP {', '.join(map(str, codes))}): the site answered but wouldn't serve "
            "the check, so they show neither up nor down."
        )
    shown = failed
    if len(failed) > FAILED_CHECKS_SHOWN:
        half = FAILED_CHECKS_SHOWN // 2
        shown = failed[:half] + failed[-half:]
        lines.append(
            f"{len(failed)} failed checks since the start; the first {half} "
            f"and the last {half} follow."
        )
    lines += [f"Failed check: {describe_check(log)}" for log in shown]

    good_since = sum(1 for log in since if log.is_up)
    if good_since:
        lines.append(
            f"{good_since} good check(s) between failures since the incident started."
        )
    return lines


def certificate_evidence(db: Session, incident: Incident) -> list[str]:
    """For a down incident, the latest certificate check, which can rule
    certificates in or out. For an SSL incident, the checks around it."""
    start = naive(incident.started_at)
    query = select(SSLLog).where(SSLLog.website_id == incident.website_id)
    if incident.kind == IncidentKind.DOWN:
        latest = db.exec(query.order_by(SSLLog.timestamp.desc())).first()
        if latest is None:
            return []
        return [f"Latest certificate check: {describe_certificate(latest)}"]

    lines = []
    last_good = db.exec(
        query.where(SSLLog.is_valid, SSLLog.timestamp < start).order_by(
            SSLLog.timestamp.desc()
        )
    ).first()
    if last_good:
        lines.append(f"Last valid certificate check: {describe_certificate(last_good)}")
    failing = db.exec(
        query.where(SSLLog.timestamp >= start).order_by(SSLLog.timestamp).limit(3)
    ).all()
    lines += [f"Certificate check: {describe_certificate(log)}" for log in failing]
    return lines


def same_time_evidence(db: Session, incident: Incident, website: Website) -> list[str]:
    """Other sites of the same user that went down around the same time: many
    at once points at something shared (the network, the checker, a host)."""
    start = as_utc(incident.started_at)
    others = db.exec(
        select(Incident)
        .join(Website, Website.id == Incident.website_id)
        .where(
            Website.user_id == website.user_id,
            Incident.website_id != website.id,
            Incident.kind == incident.kind,
            Incident.started_at >= start - AT_THE_SAME_TIME,
            Incident.started_at <= start + AT_THE_SAME_TIME,
        )
    ).all()
    total = db.exec(
        select(Website).where(
            Website.user_id == website.user_id, Website.id != website.id
        )
    ).all()
    if not total:
        return []
    return [
        f"Of the user's {len(total)} other site(s), {len(others)} had an incident "
        f"of the same kind start within 10 minutes of this one."
    ]
