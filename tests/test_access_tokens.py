"""Personal access tokens (decision 025): hashed, scoped, revocable, and unable
to make more of themselves."""

import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select

from app.api.v1.models import APIKey
from tests.test_isolation import headers_for, make_user


def make_token(client, headers, **body):
    response = client.post("/auth/api-keys", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def bob(client, test_db) -> dict:
    """A second user's login headers."""
    make_user(test_db, "bob@example.com")
    return headers_for(client, "bob@example.com")


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_a_token_is_shown_once_and_only_its_hash_is_stored(
    client, test_db, logged_in_user
):
    made = make_token(client, logged_in_user["headers"], name="Laptop", scope="read")
    token = made["key"]
    assert token.startswith("pc_") and len(token) > 40
    assert made["prefix"] == token[:8] and made["name"] == "Laptop"

    row = test_db.exec(select(APIKey)).one()
    assert row.key_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in {str(v) for v in row.model_dump().values()}

    listed = client.get("/auth/api-keys", headers=logged_in_user["headers"]).json()
    assert [t["prefix"] for t in listed] == [token[:8]]
    assert "key" not in listed[0]


def test_tokens_expire_in_90_days_unless_asked_otherwise(client, logged_in_user):
    made = make_token(client, logged_in_user["headers"])
    expires = datetime.fromisoformat(made["expires_at"]).replace(tzinfo=timezone.utc)
    assert (
        timedelta(days=89) < expires - datetime.now(timezone.utc) <= timedelta(days=90)
    )
    assert made["scope"] == "read"
    forever = make_token(client, logged_in_user["headers"], expires_in_days=None)
    assert forever["expires_at"] is None


def test_a_token_signs_in_like_a_login(client, logged_in_user):
    token = make_token(client, logged_in_user["headers"])["key"]
    response = client.get("/websites/", headers=bearer(token))
    assert response.status_code == 200


def test_a_read_token_can_only_read(client, logged_in_user):
    token = make_token(client, logged_in_user["headers"], scope="read")["key"]
    site = {"name": "Example", "url": "https://example.com"}
    response = client.post("/websites/", json=site, headers=bearer(token))
    assert response.status_code == 403
    assert "only read" in response.json()["detail"]


def test_a_write_token_can_change_things(client, logged_in_user):
    token = make_token(client, logged_in_user["headers"], scope="write")["key"]
    site = {"name": "Example", "url": "https://example.com"}
    response = client.post("/websites/", json=site, headers=bearer(token))
    assert response.status_code == 201


def test_a_token_cannot_make_or_revoke_tokens(client, logged_in_user):
    headers = logged_in_user["headers"]
    token = make_token(client, headers, scope="write")
    other = make_token(client, headers)
    made = client.post("/auth/api-keys", json={}, headers=bearer(token["key"]))
    revoked = client.delete(
        f"/auth/api-keys/{other['id']}", headers=bearer(token["key"])
    )
    assert made.status_code == 403 and revoked.status_code == 403


def test_a_revoked_token_stops_working_at_once(client, logged_in_user):
    headers = logged_in_user["headers"]
    made = make_token(client, headers)
    assert (
        client.delete(f"/auth/api-keys/{made['id']}", headers=headers).status_code
        == 204
    )
    assert client.get("/websites/", headers=bearer(made["key"])).status_code == 401


def test_an_expired_token_is_refused(client, test_db, logged_in_user):
    made = make_token(client, logged_in_user["headers"])
    row = test_db.exec(select(APIKey)).one()
    row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
        minutes=1
    )
    test_db.add(row)
    test_db.commit()
    assert client.get("/websites/", headers=bearer(made["key"])).status_code == 401


def test_an_unknown_token_is_refused(client):
    response = client.get("/websites/", headers=bearer("pc_not-a-real-token"))
    assert response.status_code == 401


def test_use_is_recorded(client, test_db, logged_in_user):
    made = make_token(client, logged_in_user["headers"])
    assert made["last_used_at"] is None
    client.get("/websites/", headers=bearer(made["key"]))
    test_db.expire_all()
    assert test_db.exec(select(APIKey)).one().last_used_at is not None


def test_you_cannot_revoke_someone_elses_token(client, logged_in_user, bob):
    made = make_token(client, logged_in_user["headers"])
    response = client.delete(f"/auth/api-keys/{made['id']}", headers=bob)
    assert response.status_code == 404
    assert client.get("/websites/", headers=bearer(made["key"])).status_code == 200


def test_you_only_see_your_own_tokens(client, logged_in_user, bob):
    make_token(client, logged_in_user["headers"])
    assert client.get("/auth/api-keys", headers=bob).json() == []


def test_a_new_token_also_works_for_the_one_off_certificate_check(
    client, logged_in_user
):
    from unittest.mock import patch

    token = make_token(client, logged_in_user["headers"])["key"]
    with patch(
        "app.api.v1.routes.ssl.check_ssl_status_task", return_value={"valid": True}
    ):
        response = client.get(
            "/ssl-checks",
            params={"url": "https://example.com"},
            headers={"X-API-Key": token},
        )
    assert response.status_code == 200
