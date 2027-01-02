"""Record the sample data the dashboard shows with ?demo.

Plays 37 days of checks for five sample sites through PulseCheck's own code
(record_check for incidents, alerts_for_incident for alerts) in an in-memory
database, then saves what the dashboard API returns. So the demo shows real
behaviour (incidents, flapping, alerts) for made-up sites, and needs no
server.

    python scripts/record_demo.py      (or: make demo-data)

Writes web/demo/dashboards.json, incidents.json, failed-checks.json,
checks.json, tokens.json and preferences.json. The same seed
gives the same files.
"""

import json
import math
import os
import random
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

# Settings the app needs to import; nothing here connects to them.
for key, value in {
    "POSTGRES_DB": "demo", "POSTGRES_USER": "demo", "POSTGRES_PASSWORD": "demo",
    "DB_HOST": "localhost", "DB_PORT": "5432", "SECRET_KEY": "demo",
    "ENCRYPTION_ALGO": "HS256", "REDIS_URL": "",
}.items():  # fmt: skip
    os.environ.setdefault(key, value)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from sqlmodel import Session, SQLModel, select  # noqa: E402

from app.alerts import alerts_for_incident  # noqa: E402
from app.api.v1.models import (  # noqa: E402
    Incident,
    IncidentKind,
    SSLLog,
    UptimeLog,
    User,
    Website,
)
from app.api.v1.routes.incidents import to_read  # noqa: E402
from app.api.v1.routes.notifications import _read as preferences  # noqa: E402
from app.api.v1.schemas import APIKeyRead, CheckRead, UptimeLogResponse  # noqa: E402
from app.dashboard import build  # noqa: E402
from app.incidents import record_check  # noqa: E402

NOW = datetime(2026, 12, 29, 14, 13, tzinfo=timezone.utc)
START = NOW - timedelta(days=37)
EVERY = timedelta(minutes=5)
OUT = Path(__file__).resolve().parent.parent / "web" / "demo"


def at(day, hour, minute):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


# Each site: typical response (ms), its spread, and when its checks fail.
SITES = [
    {
        "name": "Shop",
        "url": "https://shop.example",
        "base": 180,
        "spread": 60,
        "expires": NOW + timedelta(days=81),
        "certificate": (90, 30, "E6"),  # lifetime, renewed at, issuer
        # What the certificate and connection say (#206)
        "details": (
            "Let's Encrypt",
            "ECDSA P-256",
            "TLSv1.3",
            "shop.example, www.shop.example",
        ),
        # Down since 14:01 today; a 25-minute outage on 26 December.
        "down": [(at(29, 14, 0), NOW + EVERY), (at(26, 10, 0), at(26, 10, 25))],
    },
    {
        "name": "Blog",
        "url": "https://blog.example",
        "base": 240,
        "spread": 80,
        "expires": NOW + timedelta(days=64),
        "certificate": (90, 30, "R11"),
        "details": (
            "Let's Encrypt",
            "RSA 2048",
            "TLSv1.3",
            "blog.example, www.blog.example",
        ),
        # Flapping this afternoon: down, up, down, then back since 13:52.
        "down": [(at(29, 13, 30), at(29, 13, 35)), (at(29, 13, 40), at(29, 13, 50))],
    },
    {
        "name": "Docs",
        "url": "https://docs.example",
        "base": 95,
        "spread": 30,
        "expires": NOW + timedelta(days=12, hours=3),
        # Renewed at 30 days left all year; this time it didn't (#192).
        "certificate": (90, 30, "E5"),
        "details": ("Let's Encrypt", "ECDSA P-256", "TLSv1.3", "docs.example"),
        "down": [],
        # Three times its usual speed since 11:20 today: what the overview
        # graph is for (#191).
        "slow": [(at(29, 11, 20), NOW + EVERY, 3)],
    },
    {
        "name": "API",
        "url": "https://api.example",
        "base": 130,
        "spread": 50,
        "expires": NOW + timedelta(days=180),
        # 199 days: the longest a certificate issued since 15 March 2026 may
        # last. From 15 March 2027 it's 100, so the page gives a heads-up (#206).
        "certificate": (199, 30, "Sectigo Public Server Authentication CA DV R36"),
        "details": ("Sectigo Limited", "RSA 2048", "TLSv1.2", "api.example"),
        # A short outage on 22 December, and a certificate hiccup that day.
        "down": [(at(22, 9, 40), at(22, 9, 55))],
        "ssl_invalid": [at(22, 0, 0)],
    },
    {
        "name": "Old site",
        "url": "https://old.example",
        "base": 300,
        "spread": 90,
        "expires": None,
        "down": [],
        "paused_from": at(2, 9, 0),
    },
]


CERT_HISTORY = timedelta(days=365)


def certificate_details(site, expiry):
    """The fields a check keeps about the certificate beyond its expiry (#206)."""
    org, key, tls, names = site["details"]
    return dict(
        valid_from=expiry - timedelta(days=site["certificate"][0]),
        issuer_org=org,
        key=key,
        tls_version=tls,
        names=names,
    )


def expiry_on(site, moment):
    """The expiry date of the certificate the site served at `moment`: walk back
    from the current one, each renewed `renewed_at` days before it expired."""
    lifetime, renewed_at, _ = site["certificate"]
    expires = site["expires"]
    while moment < expires - timedelta(days=lifetime):
        expires -= timedelta(days=lifetime - renewed_at)
    return expires


def response_time(rng, site, moment):
    # Busier, slower afternoons; a little noise.
    hour = moment.hour + moment.minute / 60
    daily = 1 + 0.25 * math.sin((hour - 9) / 24 * 2 * math.pi)
    slower = next((f for a, b, f in site.get("slow", []) if a <= moment < b), 1)
    return max(
        20, round(slower * site["base"] * daily + rng.gauss(0, site["spread"] / 3))
    )


def phases(rng, ms):
    """Split a check's time into its phases (#203). Each check opens a new
    connection, so every one connects and shakes hands; a slow spell is the
    server thinking, so the extra time goes to waiting."""
    connect = max(4, round(rng.gauss(18, 4)))
    tls = max(6, round(rng.gauss(26, 5)))
    download = max(1, round(rng.gauss(6, 2)))
    wait = max(5, ms - connect - tls - download)
    return {
        "connect_ms": connect,
        "tls_ms": tls,
        "wait_ms": wait,
        "download_ms": download,
    }


MAIN_VIEWS = ("24h", "7d", "30d")


def sample_tokens():
    """Made-up access tokens for the demo's Tokens page (#202), as GET
    /auth/api-keys lists them. No secret exists behind them: the prefixes
    start with "demo" so they can't pass for real ones."""
    tokens = [
        # name, scope, prefix, made, last used, expires (days from NOW; None: never)
        ("Claude Code", "read", "demo7k2q", -9, timedelta(minutes=-4), 81),
        ("Laptop script", "write", "demo3xw8", -30, None, None),
        ("Old CI job", "read", "demo9pfm", -100, timedelta(days=-12), -10),
    ]
    return [
        APIKeyRead(
            id=UUID(int=n + 1),
            name=name,
            prefix=prefix,
            scope=scope,
            is_active=True,
            created_at=NOW + timedelta(days=made),
            expires_at=None if expires is None else NOW + timedelta(days=expires),
            last_used_at=None if used is None else NOW + used,
        ).model_dump(mode="json")
        for n, (name, scope, prefix, made, used, expires) in enumerate(tokens)
    ]


def main():
    rng = random.Random(29)
    phase_rng = random.Random(
        203
    )  # its own, so the other sample numbers stay as they were
    engine = create_engine("sqlite://", poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)

    with Session(engine) as db:
        user = User(email="demo@pulsecheck.example", password_hash="-")
        db.add(user)
        db.commit()
        websites = []
        for site in SITES:
            website = Website(
                user_id=user.id,
                name=site["name"],
                url=site["url"],
                is_active="paused_from" not in site,
                created_at=START,
                ssl_expiry_date=site["expires"],
            )
            db.add(website)
            websites.append((site, website))
        db.commit()

        def alert(incident, moment):
            db.flush()
            for notification in alerts_for_incident(db, incident, moment):
                notification.created_at = moment
                notification.status = "sent"
                notification.sent_at = moment + timedelta(seconds=20)

        # A year of daily certificate checks before the uptime history starts, so
        # the demo has renewals to learn from.
        day = (NOW - CERT_HISTORY).replace(hour=0, minute=1, second=0)
        while day < START:
            for site, website in websites:
                if site["expires"]:
                    expiry = expiry_on(site, day)
                    db.add(
                        SSLLog(
                            website_id=website.id,
                            timestamp=day,
                            is_valid=True,
                            valid_until=expiry,
                            issuer=site["certificate"][2],
                            **certificate_details(site, expiry),
                        )
                    )
            day += timedelta(days=1)
        db.commit()

        moment = START.replace(minute=1, second=0)
        while moment <= NOW:
            for site, website in websites:
                if moment >= site.get("paused_from", NOW + EVERY):
                    continue
                failing = any(a <= moment < b for a, b in site["down"])
                ms = None if failing else response_time(rng, site, moment)
                db.add(
                    UptimeLog(
                        website_id=website.id,
                        timestamp=moment,
                        is_up=not failing,
                        response_time=ms,
                        status_code=503 if failing else 200,
                        error_message="Answered with HTTP 503" if failing else None,
                        **(phases(phase_rng, ms) if ms else {}),
                    )
                )
                incident = record_check(
                    db,
                    website.id,
                    IncidentKind.DOWN,
                    ok=not failing,
                    at=moment,
                    error="Answered with HTTP 503" if failing else None,
                    status_code=503 if failing else 200,
                )
                if incident:
                    alert(incident, moment)
                # Certificates are checked once a day, at midnight.
                if moment.hour == 0 and moment.minute < 5 and site["expires"]:
                    bad = moment.replace(minute=0) in site.get("ssl_invalid", [])
                    error = "certificate has expired" if bad else None
                    expiry = expiry_on(site, moment)
                    db.add(
                        SSLLog(
                            website_id=website.id,
                            timestamp=moment,
                            is_valid=not bad,
                            error=error,
                            valid_until=None if bad else expiry,
                            issuer=None if bad else site["certificate"][2],
                            **({} if bad else certificate_details(site, expiry)),
                        )
                    )
                    ssl = record_check(
                        db,
                        website.id,
                        IncidentKind.SSL,
                        ok=not bad,
                        at=moment,
                        error=error,
                    )
                    if ssl:
                        alert(ssl, moment)
            db.commit()
            moment += EVERY

        sites = [w for _, w in websites]
        for w in sites:
            db.refresh(w)
        dashboards = {}

        def record(key, range_name, until):
            dashboards[key] = build(db, sites, range_name, now=until)

        for range_name in MAIN_VIEWS:
            record(range_name, range_name, NOW)

        incidents = db.exec(
            select(Incident, Website)
            .join(Website, Website.id == Incident.website_id)
            .order_by(Incident.resolved_at.is_not(None), Incident.started_at.desc())
        ).all()
        # to_read measures open incidents up to "now": pin it to the recording.
        import app.api.v1.routes.incidents as incidents_route

        class Recorded(datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW

        incidents_route.datetime = Recorded
        listed = [to_read(i, w, db).model_dump(mode="json") for i, w in incidents]

        # Each site's failed checks in the last 30 days, as GET
        # /websites/{id}/uptime-logs?is_up=false answers (oldest first).
        failed = {
            str(w.id): [
                UptimeLogResponse.model_validate(log).model_dump(mode="json")
                for log in db.exec(
                    select(UptimeLog)
                    .where(
                        UptimeLog.website_id == w.id,
                        UptimeLog.is_up.is_(False),
                        UptimeLog.timestamp >= NOW - timedelta(days=30),
                    )
                    .order_by(UptimeLog.timestamp)
                ).all()
            ]
            for w in sites
        }
        # Every check of the last day, as GET /checks answers, for the
        # snapshots (#218). Older slices' snapshots say the demo keeps a day.
        checks = [
            CheckRead.model_validate(log).model_dump(mode="json")
            for log in db.exec(
                select(UptimeLog)
                .where(
                    UptimeLog.website_id.in_([w.id for w in sites]),
                    UptimeLog.timestamp >= NOW - timedelta(days=1),
                )
                .order_by(UptimeLog.timestamp, UptimeLog.id)
            ).all()
        ]
        prefs = preferences(db, user).model_dump(mode="json")

    def encode(value):
        if isinstance(value, date):  # a datetime is a date too
            return value.isoformat()
        if isinstance(value, UUID):
            return str(value)
        raise TypeError(type(value))

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "dashboards.json").write_text(
        json.dumps(dashboards, default=encode, separators=(",", ":")) + "\n"
    )
    (OUT / "incidents.json").write_text(
        json.dumps({"data": listed}, separators=(",", ":")) + "\n"
    )
    (OUT / "failed-checks.json").write_text(
        json.dumps(failed, separators=(",", ":")) + "\n"
    )
    (OUT / "checks.json").write_text(
        json.dumps({"checks": checks, "truncated": False}, separators=(",", ":")) + "\n"
    )
    (OUT / "tokens.json").write_text(
        json.dumps(sample_tokens(), separators=(",", ":")) + "\n"
    )
    (OUT / "preferences.json").write_text(
        json.dumps(prefs, separators=(",", ":")) + "\n"
    )
    size = sum(p.stat().st_size for p in OUT.glob("*.json")) // 1024
    print(
        f"Recorded {len(dashboards)} dashboards and {len(listed)} incidents"
        f" ({size} KB) in {OUT}"
    )


if __name__ == "__main__":
    main()
