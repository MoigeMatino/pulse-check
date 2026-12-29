import re
from datetime import datetime, timezone
from urllib.parse import urlparse, urlsplit, urlunsplit

import validators

from app.exceptions.ssl import InvalidURLException

WHITELISTED_TLDS = {"local", "internal", "dev", "test"}


def validate_url(url: str) -> str:
    """
    Validate a URL and return its domain or full URL for HTTP requests.

    Args:
        url: The URL to validate (e.g., "https://example.com").

    Returns:
        str: The validated domain or URL (e.g., "example.com" or "https://example.com").

    Raises:
        InvalidURLException: If the URL is invalid or lacks a domain.
    """
    if not validators.url(url):
        raise InvalidURLException("Invalid URL format")

    parsed_url = urlparse(url)
    domain = parsed_url.netloc or parsed_url.path

    if not domain:
        raise InvalidURLException("Invalid URL: No domain found")

    # Validate TLD
    tld_match = re.search(r"\.([a-zA-Z]{2,})$", domain)
    if not tld_match:
        raise InvalidURLException("Invalid domain: Missing TLD (e.g., .com, .org)")

    if parsed_url.scheme not in ("http", "https"):
        raise InvalidURLException("URL must use http or https scheme")

    return domain


def normalize_url(url: str) -> str:
    """One spelling per site, so duplicates are caught however they are typed.

    Lowercase scheme and host, no default port, no trailing slash, no
    fragment, and no user name or password (they must never be stored).
    The path and query keep their case: servers may treat them as distinct.
    """
    parts = urlsplit(str(url).strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    default_port = {"http": 80, "https": 443}.get(scheme)
    netloc = host if port in (None, default_port) else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parts.path.rstrip("/"), parts.query, ""))


def as_utc(moment: datetime) -> datetime:
    """Times without a timezone come from the database and are in UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
