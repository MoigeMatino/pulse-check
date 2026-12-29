"""The words of every alert. Calm and specific: what happened, since when,
the evidence, and what happens next. Times are in UTC.

Each function returns (subject, body). Subjects work as Slack messages too.
"""

import re
from datetime import datetime, timedelta

from app.api.v1.models import Incident, Website
from app.utils.generic import as_utc


def how_long(span: timedelta) -> str:
    """'6 minutes', '1 hour 5 minutes', '2 days 3 hours'."""
    minutes = max(1, round(span.total_seconds() / 60))
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)

    def unit(n: int, word: str) -> str:
        return f"{n} {word}{'' if n == 1 else 's'}"

    if days:
        return unit(days, "day") + (f" {unit(hours, 'hour')}" if hours else "")
    if hours:
        return unit(hours, "hour") + (f" {unit(minutes, 'minute')}" if minutes else "")
    return unit(minutes, "minute")


def clock(moment: datetime) -> str:
    return as_utc(moment).strftime("%H:%M UTC")


def day(moment: datetime) -> str:
    moment = as_utc(moment)
    return f"{moment.day} {moment.strftime('%B %Y')}"


def site(website: Website) -> str:
    return f"{website.name} ({website.url})"


def plain(error: str | None, fallback: str) -> str:
    """The error without Python's SSL wrapping, which means nothing to a
    reader: "[SSL: CODE] text (_ssl.c:1007)" becomes "text". The log keeps
    the exact error."""
    if not error:
        return fallback
    error = re.sub(r"^\[SSL: [A-Z_]+\] ", "", error)
    error = re.sub(r" \(_ssl\.c:\d+\)$", "", error)
    return error


def down(website: Website, incident: Incident, now: datetime) -> tuple[str, str]:
    lasted = how_long(as_utc(now) - as_utc(incident.started_at))
    evidence = plain(incident.last_error, "no answer")
    lines = [
        f"{site(website)} has been down for {lasted}, "
        f"since {clock(incident.started_at)}.",
        f"Last check at {clock(incident.last_failed_at)}: {evidence}.",
    ]
    if incident.times_down > 1:
        lines.append(f"It has gone down {incident.times_down} times since then.")
    lines.append("We'll tell you when it's back.")
    return f"{website.name} is down", "\n".join(lines)


def back_up(website: Website, incident: Incident) -> tuple[str, str]:
    lasted = how_long(as_utc(incident.recovered_at) - as_utc(incident.started_at))
    lines = [
        f"{site(website)} is back up, since {clock(incident.recovered_at)}.",
        f"It was down for {lasted}, from {clock(incident.started_at)}.",
    ]
    if incident.times_down > 1:
        lines.append(
            f"It went down {incident.times_down} times before it settled. "
            "A site that bounces like this is often overloaded or restarting."
        )
    return f"{website.name} is back up", "\n".join(lines)


def ssl_invalid(website: Website, incident: Incident) -> tuple[str, str]:
    reason = plain(incident.last_error, "it could not be checked")
    return (
        f"The certificate for {website.name} isn't valid",
        f"Checking {site(website)} at {clock(incident.last_failed_at)}: {reason}.\n"
        "Visitors may see a security warning until it's fixed. "
        "We'll tell you when it's valid again.",
    )


def ssl_fixed(website: Website) -> tuple[str, str]:
    return (
        f"The certificate for {website.name} is valid again",
        f"{site(website)} has a valid certificate again.",
    )


def ssl_expiring(
    website: Website, expires: datetime, days_left: int, issuer: str | None
) -> tuple[str, str]:
    when = "tomorrow" if days_left <= 1 else f"in {days_left} days"
    issued = f" (issued by {issuer})" if issuer else ""
    return (
        f"The certificate for {website.name} expires {when}",
        f"The certificate for {site(website)} expires on {day(expires)}{issued}.\n"
        "Renew it before then, or visitors will see a security warning.",
    )
