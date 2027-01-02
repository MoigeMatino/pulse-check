"""Users are kept apart: one user can never see or touch another's websites.

PulseCheck shares one database between all users, and every website row
carries its owner's user_id (the "pool" model of multitenancy). These tests
are the guarantee: Bob tries every website route with Alice's website id and
must get 404, the same answer as for an id that doesn't exist, so he can't
even learn that it exists.

A new route that takes a website id, in its path or as a website_id query
parameter, must be added to ROUTES below; test_every_website_route_is_covered
fails until it is.
"""

from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import app
from app.api.v1.models import APIKey, Incident, SSLLog, UptimeLog, User, Website
from app.auth import get_password_hash

# (method, path, body): every route that takes a website id.
ROUTES = [
    ("GET", "/websites/{id}", None),
    ("PATCH", "/websites/{id}", {"name": "Taken over"}),
    ("DELETE", "/websites/{id}", None),
    ("GET", "/websites/{id}/uptime-logs", None),
    ("GET", "/websites/{id}/ssl-logs", None),
    ("POST", "/websites/{id}/ssl-checks", None),
    ("GET", "/websites/{id}/incidents", None),
    ("GET", "/dashboard?website_id={id}", None),
    # A snapshot's checks (#218): the window is required, so it rides along.
    (
        "GET",
        "/checks?website_id={id}&start=2026-12-29T13:30:00&end=2026-12-29T14:00:00",
        None,
    ),
]


def make_user(test_db: Session, email: str) -> User:
    user = User(id=uuid4(), email=email, password_hash=get_password_hash("Password1"))
    test_db.add(user)
    test_db.commit()
    return user


def headers_for(client, email: str) -> dict:
    response = client.post(
        "/auth/login", data={"username": email, "password": "Password1"}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def alice_site(test_db: Session) -> Website:
    alice = make_user(test_db, "alice@example.com")
    site = Website(
        id=uuid4(), user_id=alice.id, name="Alice's shop", url="https://shop.example"
    )
    test_db.add(site)
    test_db.commit()
    now = datetime.now(timezone.utc)
    test_db.add(UptimeLog(website_id=site.id, timestamp=now, is_up=True))
    test_db.add(SSLLog(website_id=site.id, is_valid=True))
    test_db.add(
        Incident(website_id=site.id, kind="down", started_at=now, last_failed_at=now)
    )
    test_db.commit()
    return site


@pytest.fixture
def bob(client, test_db: Session) -> dict:
    make_user(test_db, "bob@example.com")
    return headers_for(client, "bob@example.com")


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_another_users_website_looks_like_it_does_not_exist(
    client, test_db, alice_site, bob, method, path, body
):
    url = path.format(id=alice_site.id)
    with patch("app.api.v1.routes.ssl.check_ssl_status_task.delay") as delay:
        theirs = client.request(method, url, json=body, headers=bob)
        missing = client.request(
            method, path.format(id=uuid4()), json=body, headers=bob
        )

    assert theirs.status_code == 404
    assert theirs.status_code == missing.status_code
    delay.assert_not_called()  # no check was triggered on Alice's site
    test_db.refresh(alice_site)
    assert alice_site.name == "Alice's shop"  # not renamed, not deleted


def test_every_website_route_is_covered():
    # Parameters after the website's id (a required window, say) don't change the route.
    covered = {(method, path.split("&")[0]) for method, path, _ in ROUTES}
    for route in app.routes:
        path = getattr(route, "path", "").removeprefix("/api/v1")
        dependant = getattr(route, "dependant", None)
        query = {p.name for p in dependant.query_params} if dependant else set()
        if "{website_id}" in path:
            path = path.replace("{website_id}", "{id}")
        elif "website_id" in query:
            path += "?website_id={id}"
        else:
            continue
        for method in route.methods:
            assert (method, path) in covered, f"add {method} {path} to ROUTES"


def test_lists_and_search_show_only_your_websites(client, alice_site, bob):
    assert client.get("/websites/", headers=bob).json()["data"] == []
    found = client.get("/websites/search", params={"q": "shop"}, headers=bob)
    assert found.json()["data"] == []
    assert client.get("/incidents", headers=bob).json()["data"] == []
    assert client.get("/dashboard", headers=bob).json()["sites"] == []


# --- The same URL, different users -------------------------------------------


def test_two_users_can_watch_the_same_url(client, test_db, bob):
    # Both add it through the API, so both URLs are stored the same way.
    make_user(test_db, "alice@example.com")
    alice = headers_for(client, "alice@example.com")
    site = {"user_id": str(uuid4()), "name": "Shop", "url": "https://shop.example"}

    assert client.post("/websites/", json=site, headers=alice).status_code == 201
    response = client.post("/websites/", json=site, headers=bob)
    assert response.status_code == 201


def test_you_cannot_add_the_same_url_twice(client, alice_site, bob):
    site = {"user_id": str(uuid4()), "name": "Shop", "url": "https://shop.example"}
    assert client.post("/websites/", json=site, headers=bob).status_code == 201

    again = dict(site, url="HTTPS://Shop.Example:443/")  # same site, typed differently
    response = client.post("/websites/", json=again, headers=bob)
    assert response.status_code == 400
    assert "already exists in your account" in response.json()["detail"]


def test_changing_a_url_to_one_you_already_have_is_refused(client, test_db, bob):
    sites = [
        {"user_id": str(uuid4()), "name": n, "url": u}
        for n, u in [("One", "https://one.example"), ("Two", "https://two.example")]
    ]
    ids = [client.post("/websites/", json=s, headers=bob).json()["id"] for s in sites]

    response = client.patch(
        f"/websites/{ids[1]}", json={"url": "https://one.example/"}, headers=bob
    )
    assert response.status_code == 400  # not a 500 from the database constraint


def test_the_database_refuses_a_duplicate_even_without_the_api(test_db, alice_site):
    test_db.add(
        Website(id=uuid4(), user_id=alice_site.user_id, name="Copy", url=alice_site.url)
    )
    with pytest.raises(IntegrityError):
        test_db.commit()
    test_db.rollback()


# --- API keys belong to a user -----------------------------------------------


def test_a_new_api_key_belongs_to_its_user(client, test_db, bob):
    response = client.post("/auth/api-keys", headers=bob)
    assert response.status_code == 201

    key = test_db.exec(select(APIKey)).one()
    bob_user = test_db.exec(select(User).where(User.email == "bob@example.com")).one()
    assert key.owner == bob_user.id
