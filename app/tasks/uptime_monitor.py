import logging
import random
import socket
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from uuid import UUID

import httpx
from celery.utils.log import get_task_logger
from ping3 import ping
from sqlalchemy.exc import OperationalError
from sqlmodel import select

from app.alerts import alerts_for_incident
from app.api.v1.models import IncidentKind, UptimeLog, Website
from app.core.worker import celery_app
from app.dependencies.db import SessionLocal
from app.exceptions.ssl import InvalidURLException
from app.explainer import request_explanation, wants_explanation
from app.incidents import record_check, resolve_quiet_incidents
from app.tasks import explainer
from app.tasks.notifier import dispatch, ids_of, stuck_notifications
from app.utils.generic import validate_url
from app.utils.network import BlockedAddressError, public_addresses

logging.basicConfig(level=logging.INFO)
logger = get_task_logger(__name__)

UPTIME_CHECK_INTERVAL_MINUTES = 5  # Interval for uptime checks in minutes
CHECK_TIMEOUT_SECONDS = 10
BASE_RETRY_DELAY = 30  # Base delay for retries in seconds


def backoff(retries: int) -> float:
    """Exponential backoff with full jitter: 0 to 30s, then 0 to 60s, ..."""
    return random.uniform(0, BASE_RETRY_DELAY * (2**retries))


@celery_app.task(bind=True, max_retries=3)
def schedule_uptime_checks(self):
    """Queue an uptime check for every active website that is due for one.

    A website is due if it has never been checked, or was last checked at
    least UPTIME_CHECK_INTERVAL_MINUTES ago.
    """
    now = datetime.now(timezone.utc)
    try:
        with SessionLocal() as db:
            statement = select(Website).where(
                Website.is_active.is_(True),
                Website.uptime_last_checked.is_(None)
                | (
                    Website.uptime_last_checked
                    <= now - timedelta(minutes=UPTIME_CHECK_INTERVAL_MINUTES)
                ),
            )
            websites = db.exec(statement).all()
            resolved = resolve_quiet_incidents(db, now)
            if resolved:
                queued = [n for i in resolved for n in alerts_for_incident(db, i, now)]
                queued_ids = ids_of(queued, db)
                db.commit()
                dispatch(queued_ids)
                logger.info(f"Resolved {len(resolved)} incidents no longer checked.")
            stuck = stuck_notifications(db, now)
            if stuck:
                logger.warning(f"Sending {len(stuck)} notifications left unqueued.")
                dispatch(stuck)
            if not websites:
                logger.info("No websites due for uptime check.")
                return 0
            for website in websites:
                check_type = website.check_type or "http"
                check_website_uptime.delay(
                    website.url,
                    str(website.id),
                    getattr(check_type, "value", check_type),
                )
                website.uptime_last_checked = now
                db.add(website)
            db.commit()
            logger.info(f"Uptime checks queued for {len(websites)} websites.")
            return len(websites)
    except OperationalError as e:
        # The database is unreachable: try again later, with jitter.
        delay = backoff(self.request.retries)
        logger.error(f"Database connection error: {e}, retrying in {delay:.2f}s")
        raise self.retry(exc=e, countdown=delay)


# Who is asking, as every check says it. Some sites refuse clients that don't
# say (Wikipedia answers 403 to httpx's default, "python-httpx/..."); a name and
# a link also let a site's owner see what the requests are and allow them.
USER_AGENT = (
    "PulseCheck/1.0 (uptime monitor; +https://github.com/MoigeMatino/pulse-check)"
)


def refuse_private_host(request: httpx.Request) -> None:
    public_addresses(request.url.host)


# Answers that mean "I won't serve you", not "I'm broken": the site is there,
# but refuses automated checks (Reddit refuses cloud providers' addresses).
# Other 4xx (404, 410) mean the page is wrong, and 5xx the server is failing:
# those stay down.
REFUSALS = {401, 403, 429}


PHASES = ("connect_ms", "tls_ms", "wait_ms", "download_ms")
# Which of httpcore's trace steps makes up each phase (#203). DNS happens inside
# connect_tcp, so connecting includes the address lookup.
PHASE_STEPS = {
    "connect_tcp": "connect_ms",
    "start_tls": "tls_ms",
    "send_request_headers": "wait_ms",
    "send_request_body": "wait_ms",
    "receive_response_headers": "wait_ms",
    "receive_response_body": "download_ms",
}


class PhaseTimer:
    """httpcore's `trace` extension calls this as each step of a request
    starts and completes. With redirects it sees every request; a new request
    starts once the last one's answer is read, so only the final request's
    phases are kept: the one whose answer the check judges."""

    def __init__(self, clock=None):
        self.clock = clock or (lambda: time.perf_counter() * 1000)
        self.spent: dict[str, float] = {}
        self.started: dict[str, float] = {}
        self.answered = False

    def __call__(self, name: str, info: dict | None = None) -> None:
        step, _, moment = name.rpartition(".")
        phase = PHASE_STEPS.get(step.rpartition(".")[2])
        if phase is None:
            return
        if moment == "started":
            if self.answered:  # the start of the next request (a redirect)
                self.spent, self.started, self.answered = {}, {}, False
            self.started[phase] = self.clock()
        elif moment == "complete" and phase in self.started:
            took = self.clock() - self.started.pop(phase)
            self.spent[phase] = self.spent.get(phase, 0) + took
            if phase == "download_ms":
                self.answered = True

    def phases(self, secure: bool) -> dict:
        """Milliseconds per phase, or all None if no answer was read. A reused
        connection has no connecting or handshake this time: 0, not unknown.
        Plain http has no handshake at all: None."""
        if not self.answered:
            return dict.fromkeys(PHASES)
        found = {p: round(self.spent.get(p, 0)) for p in PHASES}
        if not secure:
            found["tls_ms"] = None
        return found


def check_http(url: str) -> dict:
    """Request the page, following redirects. Up means the final answer is
    below 400: a site that redirects to its login page is still up. A refusal
    (REFUSALS) is neither up nor down."""
    with httpx.Client(
        timeout=CHECK_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},  # on redirects too
        # Runs before every request, redirects included: a public site must
        # not be able to redirect the check into a private network.
        event_hooks={"request": [refuse_private_host]},
    ) as client:
        timer = PhaseTimer()
        response = client.get(url, extensions={"trace": timer})
    phases = timer.phases(secure=response.url.scheme == "https")
    if response.status_code in REFUSALS:
        return {
            "is_up": False,
            "refused": True,
            "status_code": response.status_code,
            "response_time": round(response.elapsed.total_seconds() * 1000),
            "error_message": f"Refused the check with HTTP {response.status_code}: "
            "the site answered, but won't serve automated checks",
            **phases,
        }
    is_up = response.status_code < 400
    return {
        "is_up": is_up,
        "refused": False,
        "status_code": response.status_code,
        "response_time": round(response.elapsed.total_seconds() * 1000),
        "error_message": None
        if is_up
        else f"Answered with HTTP {response.status_code}",
        **phases,
    }


def check_ping(url: str) -> dict:
    """Ping the URL's host. ping3 returns seconds, None on timeout, False on error."""
    address = public_addresses(urlparse(url).hostname)[0]
    seconds = ping(address, timeout=CHECK_TIMEOUT_SECONDS)
    if seconds is None:
        error = f"No answer to ping within {CHECK_TIMEOUT_SECONDS} seconds"
    elif seconds is False:
        error = "Ping failed"
    else:
        error = None
    return {
        "is_up": error is None,
        "refused": False,
        "status_code": None,
        "response_time": round(seconds * 1000) if error is None else None,
        "error_message": error,
    }


@celery_app.task(bind=True, max_retries=3)
def check_website_uptime(self, url: str, website_id: str, check_type: str = "http"):
    """Check whether a website answers, and record the result in UptimeLog.

    A timeout is retried (with backoff) before the site is recorded as down,
    so one slow answer does not count as an outage.
    """
    try:
        # Celery sends arguments as JSON, so the id arrives as a string.
        website_uuid = UUID(website_id)
    except ValueError:
        logger.error(f"Invalid website_id: {website_id}")
        return {"website_id": website_id, "error": "Invalid website_id"}

    check_type = str(check_type).lower()
    if check_type not in ("http", "ping"):
        logger.error(f"Invalid check_type: {check_type}")
        return {"website_id": website_id, "error": "Invalid check_type"}

    try:
        validate_url(url)
        result = check_http(url) if check_type == "http" else check_ping(url)
    except httpx.TimeoutException as exc:
        if self.request.retries < self.max_retries:
            delay = backoff(self.request.retries)
            logger.warning(f"Timeout checking {url}, retrying in {delay:.2f}s")
            raise self.retry(exc=exc, countdown=delay)
        result = down(f"No answer within {CHECK_TIMEOUT_SECONDS} seconds")
    except httpx.HTTPError as exc:
        # Could not connect, DNS failure, broken TLS, too many redirects...
        result = down(str(exc) or type(exc).__name__)
    except socket.gaierror:
        result = down("The host name could not be resolved")
    except (InvalidURLException, BlockedAddressError) as exc:
        result = down(str(exc))
    except OSError as exc:
        # The server itself cannot send pings (no permission for ICMP sockets).
        # That says nothing about the website, so nothing is recorded.
        logger.error(f"Ping is not available on this server: {exc}")
        return {"website_id": website_id, "error": "Ping is not available"}

    try:
        with SessionLocal() as db:
            checked_at = datetime.now(timezone.utc)
            db.add(UptimeLog(website_id=website_uuid, timestamp=checked_at, **result))
            if result["refused"]:
                # No verdict: leave any incident as it is, alert nobody.
                db.commit()
                return {"website_id": website_id, "is_up": None, "refused": True}
            incident = record_check(
                db,
                website_uuid,
                IncidentKind.DOWN,
                ok=result["is_up"],
                at=checked_at,
                error=result["error_message"],
                status_code=result["status_code"],
            )
            queued = []
            to_explain = None
            if incident:
                db.flush()  # gives a new incident its id
                queued = alerts_for_incident(db, incident, checked_at)
                if wants_explanation(db, incident, ok=result["is_up"]):
                    to_explain = request_explanation(db, incident)
            queued_ids = ids_of(queued, db)
            db.commit()
        dispatch(queued_ids)
        explainer.queue(to_explain)
    except OperationalError as e:
        delay = backoff(self.request.retries)
        logger.error(f"Database error saving uptime log for {url}: {e}")
        raise self.retry(exc=e, countdown=delay)

    return {
        "website_id": website_id,
        "is_up": result["is_up"],
        "response_time": result["response_time"],
    }


def down(error_message: str) -> dict:
    return {
        "is_up": False,
        "refused": False,
        "status_code": None,
        "response_time": None,
        "error_message": error_message,
    }
