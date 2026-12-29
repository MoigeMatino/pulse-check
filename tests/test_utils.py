from app.exceptions.ssl import InvalidURLException
from app.utils.generic import validate_url


def test_validate_url_success():
    url = "https://example.com"
    expected_domain = "example.com"
    result = validate_url(url)
    assert result == expected_domain


def test_validate_url_invalid_format():
    url = "invalid_url"
    try:
        validate_url(url)
    except Exception as e:
        assert isinstance(e, InvalidURLException)
        assert str(e) == "Invalid URL format"


def test_validate_url_invalid_tld():
    url = "https://example.invalidtld"
    try:
        validate_url(url)
    except Exception as e:
        assert isinstance(e, InvalidURLException)
        assert str(e) == "Invalid domain: Missing TLD (e.g., .com, .org)"


def test_validate_url_invalid_scheme():
    url = "ftp://example.com"
    try:
        validate_url(url)
    except Exception as e:
        assert isinstance(e, InvalidURLException)
        assert str(e) == "URL must use http or https scheme"


def test_database_url_includes_the_port():
    from app.core.config import Settings
    from app.dependencies.db import database_url

    settings = Settings(
        postgres_db="pulse",
        postgres_user="me",
        postgres_password="pw",
        db_host="db",
        db_port="5433",
        secret_key="x",
        encryption_algo="HS256",
    )
    assert database_url(settings) == "postgresql://me:pw@db:5433/pulse"
