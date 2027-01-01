"""Checks never reach private networks, and URLs have one spelling."""

import socket
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from sqlmodel import Session, select

import app.tasks.uptime_monitor  # noqa: F401
from app.api.v1.models import APIKey, UptimeLog, User, Website
from app.auth import hash_refresh_token
from app.tasks.ssl_checker import check_ssl_status_task
from app.tasks.uptime_monitor import check_website_uptime
from app.utils.generic import normalize_url
from app.utils.network import BlockedAddressError, is_public, public_addresses

# --- Which addresses are refused ---------------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",  # this machine
        "10.0.0.5",  # private networks
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata service
        "100.64.0.1",  # carrier-grade NAT
        "0.0.0.0",
        "224.0.0.1",  # multicast
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:127.0.0.1",  # IPv4 written as IPv6
    ],
)
def test_private_and_reserved_addresses_are_refused(address):
    assert not is_public(address)


@pytest.mark.parametrize("address", ["93.184.215.14", "1.1.1.1", "2606:4700::1111"])
def test_public_addresses_are_allowed(address):
    assert is_public(address)


def test_one_private_address_is_enough_to_refuse(fake_dns):
    fake_dns["mixed.example"] = ["93.184.215.14", "10.0.0.5"]
    with pytest.raises(BlockedAddressError):
        public_addresses("mixed.example")


# --- URL spelling ------------------------------------------------------------


@pytest.mark.parametrize(
    "typed",
    [
        "https://example.com",
        "https://example.com/",
        "HTTPS://Example.COM",
        "https://example.com:443/",
        "https://user:secret@example.com/",
        "https://example.com/#top",
    ],
)
def test_one_spelling_per_site(typed):
    assert normalize_url(typed) == "https://example.com"


def test_path_query_and_other_ports_are_kept():
    assert (
        normalize_url("https://Example.com:8443/Status/?full=1")
        == "https://example.com:8443/Status?full=1"
    )


# --- The API refuses private hosts -------------------------------------------


@pytest.fixture
def headers(client, logged_in_user) -> dict:
    return logged_in_user["headers"]


def test_adding_a_site_on_a_private_address_is_refused(client, fake_dns, headers):
    fake_dns["internal.example.com"] = ["10.0.0.5"]
    site = {
        "user_id": str(uuid4()),
        "name": "DB",
        "url": "https://internal.example.com",
    }

    response = client.post("/websites/", json=site, headers=headers)

    assert response.status_code == 422
    assert "private or reserved address" in response.json()["detail"]


def test_changing_a_site_to_a_private_address_is_refused(client, fake_dns, headers):
    fake_dns["metadata.example.com"] = ["169.254.169.254"]
    site = {"user_id": str(uuid4()), "name": "Shop", "url": "https://shop.example"}
    site_id = client.post("/websites/", json=site, headers=headers).json()["id"]

    response = client.patch(
        f"/websites/{site_id}",
        json={"url": "https://metadata.example.com"},
        headers=headers,
    )
    assert response.status_code == 422


def test_a_name_that_does_not_resolve_yet_can_be_added(client, headers):
    def no_such_host(host):
        raise socket.gaierror("Name or service not known")

    site = {"user_id": str(uuid4()), "name": "New", "url": "https://soon.example"}
    with patch("app.utils.network.resolve", side_effect=no_such_host):
        response = client.post("/websites/", json=site, headers=headers)
    assert response.status_code == 201


def test_one_off_ssl_check_of_a_private_address_is_refused(client, test_db, fake_dns):
    test_db.add(APIKey(key_hash=hash_refresh_token("test-key"), prefix="test-key"))
    test_db.commit()
    fake_dns["internal.example.com"] = ["192.168.1.10"]

    with patch("app.api.v1.routes.ssl.check_ssl_status_task") as check:
        response = client.get(
            "/ssl-checks",
            params={"url": "https://internal.example.com"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 422
    check.assert_not_called()


# --- The checks refuse private hosts too (DNS can change after saving) -------


@contextmanager
def recording_transport(response: httpx.Response | None = None):
    """Replace the network: record each host requested, answer with response."""
    requested = []

    def handler(request):
        requested.append(request.url.host)
        return response or httpx.Response(200, stream=httpx.ByteStream(b"ok"))

    real_client = httpx.Client

    def client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)

    with patch("app.tasks.uptime_monitor.httpx.Client", side_effect=client):
        yield requested


@pytest.fixture
def website(test_db: Session) -> Website:
    user = User(id=uuid4(), email="owner@example.com", password_hash="x")
    site = Website(id=uuid4(), user_id=user.id, name="Shop", url="https://shop.example")
    test_db.add_all([user, site])
    test_db.commit()
    return site


def test_uptime_check_of_a_host_now_pointing_inside_is_refused(
    test_db, fake_dns, website
):
    fake_dns["shop.example"] = ["127.0.0.1"]
    with recording_transport() as requested:
        result = check_website_uptime.run(website.url, str(website.id), "http")

    assert requested == []  # nothing left the machine
    assert result["is_up"] is False
    log = test_db.exec(select(UptimeLog)).one()
    assert "private or reserved address" in log.error_message


def test_a_redirect_into_a_private_network_is_not_followed(test_db, fake_dns, website):
    fake_dns["internal.example.com"] = ["10.0.0.5"]
    redirect = httpx.Response(
        302,
        headers={"Location": "http://internal.example.com/admin"},
        stream=httpx.ByteStream(b""),
    )
    with recording_transport(redirect) as requested:
        check_website_uptime.run(website.url, str(website.id), "http")

    assert requested == ["shop.example"]  # the internal host was never requested
    log = test_db.exec(select(UptimeLog)).one()
    assert log.is_up is False
    assert "internal.example.com points to a private" in log.error_message


def test_ssl_check_of_a_host_now_pointing_inside_is_refused(fake_dns, website):
    fake_dns["shop.example"] = ["10.1.2.3"]
    with patch("app.tasks.ssl_checker.socket.create_connection") as connect:
        result = check_ssl_status_task.run(website.url, str(website.id))

    connect.assert_not_called()
    assert result["valid"] is False
    assert "private or reserved address" in result["error"]


def test_ping_of_a_host_now_pointing_inside_is_refused(test_db, fake_dns, website):
    fake_dns["shop.example"] = ["192.168.0.1"]
    with patch("app.tasks.uptime_monitor.ping") as ping:
        check_website_uptime.run(website.url, str(website.id), "ping")

    ping.assert_not_called()
    assert test_db.exec(select(UptimeLog)).one().is_up is False
