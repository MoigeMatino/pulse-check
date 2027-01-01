import logging
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse
from uuid import UUID

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, ed448, ed25519, rsa
from sqlmodel import select

from app.alerts import alerts_for_incident, expiry_reminders
from app.api.v1.models import AdHocSSLLog, IncidentKind, SSLLog, Website
from app.core.worker import celery_app
from app.dependencies.db import SessionLocal
from app.explainer import request_explanation, wants_explanation
from app.incidents import record_check
from app.tasks import explainer
from app.tasks.notifier import dispatch, ids_of
from app.utils.generic import validate_url
from app.utils.network import public_addresses

logger = logging.getLogger(__name__)

# How long to wait for the connection and the TLS handshake. Without a limit,
# one host that never answers would hold a worker forever.
SSL_TIMEOUT_SECONDS = 10
DEFAULT_WARNING_DAYS = 30


# How many of a certificate's names to keep. A few certificates cover hundreds.
MAX_NAMES = 20


@dataclass
class Certificate:
    """What a check learns about a site's certificate and its connection."""

    expiry: datetime
    issuer: str  # the issuing certificate's name, such as "R3"
    issued: Optional[datetime] = None  # its start of validity (#206)
    issuer_org: Optional[str] = None  # the organisation, such as "Let's Encrypt"
    key: Optional[str] = None  # "ECDSA P-256", "RSA 2048"
    names: Optional[str] = None  # the names it covers, comma-separated
    tls_version: Optional[str] = None  # "TLSv1.3"


CURVES = {"secp256r1": "P-256", "secp384r1": "P-384", "secp521r1": "P-521"}


def key_words(public_key) -> Optional[str]:
    """A certificate's key in the words people use: "ECDSA P-256", "RSA 2048"."""
    if isinstance(public_key, rsa.RSAPublicKey):
        return f"RSA {public_key.key_size}"
    if isinstance(public_key, ec.EllipticCurvePublicKey):
        return f"ECDSA {CURVES.get(public_key.curve.name, public_key.curve.name)}"
    if isinstance(public_key, ed25519.Ed25519PublicKey):
        return "Ed25519"
    if isinstance(public_key, ed448.Ed448PublicKey):
        return "Ed448"
    return None


def first_attribute(name: x509.Name, oid) -> Optional[str]:
    found = name.get_attributes_for_oid(oid)
    return str(found[0].value) if found else None


def describe(cert: x509.Certificate, tls_version: Optional[str]) -> Certificate:
    """Everything kept from one certificate. Only what's in it: no extra lookups."""
    try:
        alt = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        names = alt.value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        names = []
    return Certificate(
        expiry=cert.not_valid_after_utc,
        issuer=first_attribute(cert.issuer, x509.NameOID.COMMON_NAME) or "",
        issued=cert.not_valid_before_utc,
        issuer_org=first_attribute(cert.issuer, x509.NameOID.ORGANIZATION_NAME),
        key=key_words(cert.public_key()),
        names=", ".join(names[:MAX_NAMES]) or None,
        tls_version=tls_version,
    )


def read_certificate(url: str) -> Certificate:
    """Open a TLS connection to the URL's host and describe its certificate.

    Raises on any failure, including a certificate the system does not trust
    (expired, self-signed, wrong host name): those are exactly what we report.
    """
    validate_url(url)
    parsed = urlparse(url)
    host, port = parsed.hostname, parsed.port or 443
    # Connect to the address that passed the check, not to the name, so DNS
    # can't answer differently between the check and the connection.
    address = public_addresses(host)[0]
    context = ssl.create_default_context()
    with socket.create_connection((address, port), timeout=SSL_TIMEOUT_SECONDS) as sock:
        with context.wrap_socket(sock, server_hostname=host) as tls:
            der = tls.getpeercert(binary_form=True)
            version = tls.version()
    return describe(x509.load_der_x509_certificate(der), version)


def _save(
    url: str,
    website_id: Optional[UUID],
    api_key_id: Optional[UUID],
    *,
    is_valid: bool,
    valid_until: Optional[datetime] = None,
    issuer: Optional[str] = None,
    error: Optional[str] = None,
    certificate: Optional[Certificate] = None,
) -> None:
    """Record one check: in SSLLog for a saved website, AdHocSSLLog otherwise.
    For a saved website, also move its incident along and queue any alert."""
    fields = dict(
        valid_until=valid_until, issuer=issuer, is_valid=is_valid, error=error
    )
    queued, queued_ids, to_explain = [], [], None
    with SessionLocal() as db:
        if website_id:
            checked_at = datetime.now(timezone.utc)
            details = {}
            if certificate:  # the extra facts, for the Certificates page (#206)
                details = dict(
                    valid_from=certificate.issued,
                    issuer_org=certificate.issuer_org,
                    key=certificate.key,
                    names=certificate.names,
                    tls_version=certificate.tls_version,
                )
            db.add(
                SSLLog(website_id=website_id, timestamp=checked_at, **fields, **details)
            )
            incident = record_check(
                db,
                website_id,
                IncidentKind.SSL,
                ok=is_valid,
                at=checked_at,
                error=error,
            )
            website = db.get(Website, website_id)
            if website:
                website.ssl_last_checked = checked_at
                if valid_until:
                    website.ssl_expiry_date = valid_until
                db.add(website)
            if incident:
                db.flush()  # gives a new incident its id
                queued += alerts_for_incident(db, incident, checked_at)
                if wants_explanation(db, incident, ok=is_valid):
                    to_explain = request_explanation(db, incident)
            if website and is_valid and valid_until:
                queued += expiry_reminders(db, website, valid_until, issuer, checked_at)
        else:
            db.add(AdHocSSLLog(url=url, api_key_id=api_key_id, **fields))
        queued_ids = ids_of(queued, db)
        db.commit()
    dispatch(queued_ids)
    explainer.queue(to_explain)


@celery_app.task
def check_ssl_status_task(
    url: str, website_id: Optional[str] = None, api_key_id: Optional[str] = None
) -> dict:
    """
    Check the certificate of a saved website (website_id) or of any URL
    (a one-off check, optionally made with an API key), record the result,
    and return it in the shape of SSLStatusResponse.
    """
    # Celery sends arguments as JSON, so ids arrive as strings.
    website_id = UUID(str(website_id)) if website_id else None
    api_key_id = UUID(str(api_key_id)) if api_key_id else None

    try:
        certificate = read_certificate(url)
    except Exception as e:
        error = str(e) or type(e).__name__
        logger.warning(f"SSL check failed for {url}: {error}")
        _save(url, website_id, api_key_id, is_valid=False, error=error)
        return {
            "valid": False,
            "expiry_date": None,
            "days_remaining": None,
            "issuer": None,
            "needs_renewal": None,
            "error": error,
        }

    expiry, issuer = certificate.expiry, certificate.issuer
    days_remaining = (expiry - datetime.now(timezone.utc)).days
    _save(
        url,
        website_id,
        api_key_id,
        is_valid=True,
        valid_until=expiry,
        issuer=issuer,
        certificate=certificate,
    )
    return {
        "valid": True,
        "expiry_date": expiry.isoformat(),
        "days_remaining": days_remaining,
        "issuer": issuer,
        "needs_renewal": days_remaining <= DEFAULT_WARNING_DAYS,
        "error": None,
    }


@celery_app.task
def periodic_ssl_check():
    """
    Check the certificate of every active website with SSL checks switched on.
    """
    with SessionLocal() as db:
        websites = db.exec(
            select(Website).where(
                Website.is_active.is_(True) & Website.ssl_check_enabled.is_(True)
            )
        ).all()
        for website in websites:
            check_ssl_status_task.delay(website.url, str(website.id))
