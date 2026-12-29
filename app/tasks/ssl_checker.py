import logging
import socket
import ssl
from datetime import datetime
from typing import Optional
from uuid import UUID

from cryptography import x509
from cryptography.hazmat.backends import default_backend
from sqlmodel import select

from app.api.v1.models import AdHocSSLLog, SSLLog, Website
from app.api.v1.schemas import SSLStatusResponse
from app.core.worker import celery_app
from app.dependencies.db import SessionLocal
from app.utils.generic import validate_url

logger = logging.getLogger(__name__)


@celery_app.task
def check_ssl_status_task(
    url: str, website_id: Optional[str] = None, api_key_id: Optional[str] = None
) -> SSLStatusResponse:
    """
    Celery task to check SSL certificate status for a given website or URL
    """
    # Celery sends arguments as JSON, so ids arrive as strings.
    website_id = UUID(str(website_id)) if website_id else None
    api_key_id = UUID(str(api_key_id)) if api_key_id else None
    try:
        # Validate and extract domain from URL
        domain = validate_url(url)

        # Create SSL context
        context = ssl.create_default_context()

        # Establish a TCP connection
        with socket.create_connection((domain, 443)) as sock:
            with context.wrap_socket(sock, server_hostname=domain) as ssock:
                cert_binary = ssock.getpeercert(binary_form=True)
                cert = x509.load_der_x509_certificate(cert_binary, default_backend())

                expiry_date = cert.not_valid_after
                days_remaining = (expiry_date - datetime.now()).days
                issuer = cert.issuer.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[
                    0
                ].value

                result = {
                    "valid": True,
                    "expiry_date": expiry_date.isoformat(),
                    "days_remaining": days_remaining,
                    "issuer": issuer,
                    "needs_renewal": days_remaining <= 30,  # Example threshold
                    "error": None,
                }

                # Log the result to the database (if website_id is provided)
                with SessionLocal() as db:
                    if website_id:
                        ssl_log = SSLLog(
                            website_id=website_id,
                            valid_until=expiry_date,
                            issuer=issuer,
                            is_valid=True,
                            error=None,
                        )
                        db.add(ssl_log)
                    else:
                        adhoc_ssl_log = AdHocSSLLog(
                            url=url,
                            api_key_id=api_key_id,
                            valid_until=expiry_date,
                            issuer=issuer,
                            is_valid=True,
                            error=None,
                        )
                    db.add(adhoc_ssl_log)
                db.commit()
                return result

    except Exception as e:
        logger.error(f"Error checking SSL status for {url}: {e}")
        result = {
            "valid": False,
            "expiry_date": None,
            "days_remaining": None,
            "issuer": None,
            "needs_renewal": None,
            "error": str(e),
        }

        # Log the error to the database (if website_id is provided)
        with SessionLocal() as db:
            if website_id:
                ssl_log = SSLLog(
                    website_id=website_id,
                    valid_until=None,
                    issuer=None,
                    is_valid=False,
                    error=str(e),
                )
                db.add(ssl_log)
            else:
                adhoc_ssl_log = AdHocSSLLog(
                    url=url,
                    api_key_id=api_key_id,
                    valid_until=None,
                    issuer=None,
                    is_valid=False,
                    error=str(e),
                )
            db.commit()
        return result


@celery_app.task
def periodic_ssl_check():
    """
    Periodic task to check SSL status for all websites in the database
    Works well when the number of websites to be checked is small
    If the number of website grows, might be better to check the active
    websites only
    """
    with SessionLocal() as db:
        websites = db.exec(
            select(Website).where(
                Website.is_active.is_(True) & Website.ssl_check_enabled.is_(True)
            )
        ).all()
        for website in websites:
            check_ssl_status_task.delay(website.url, website.id)
