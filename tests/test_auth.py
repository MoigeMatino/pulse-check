from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from sqlmodel import Session, select

from app.api.v1.models import APIKey, RefreshToken, User
from app.auth import get_password_hash, hash_refresh_token, verify_token


def test_register_user(client, test_db: Session):
    new_user = {
        "email": "newuser@example.com",
        "password": "NewUserPass1",  # meets the password rule in UserCreate
        "slack_webhook": "https://hooks.slack.com/services/T00000000/B00000000/",
        "phone_number": "+1234567890",
    }
    response = client.post("/auth/register", json=new_user)
    assert response.status_code == 201
    assert response.json()["email"] == new_user["email"]
    assert response.json()["slack_webhook"] == new_user["slack_webhook"]
    assert response.json()["phone_number"] == new_user["phone_number"]
    assert response.json()["is_active"] is True

    # Verify user in database
    user = test_db.exec(select(User).where(User.email == new_user["email"])).first()
    assert user is not None
    assert user.password_hash != new_user["password"]


def test_login_user(client, test_db: Session):
    user = User(
        id=uuid4(),
        name="Test User",
        email="testuser@email.com",
        password_hash="$2a$12$4V0eTBxLKC7TPnnDXq/iAuRmxcTR6MhNJT18ihePzq23RbFc1XB6W",
    )
    test_db.add(user)
    test_db.commit()

    response = client.post(
        "/auth/login", data={"username": "testuser@email.com", "password": "mypassword"}
    )
    assert response.status_code == 200
    assert "access_token" in response.json()


def test_login_unregistered_user(client):
    response = client.post(
        "/auth/login",
        data={"username": "unregistereduser@example.com", "password": "wrongpassword"},
    )
    assert response.status_code == 401


def test_refresh_token_with_cookie(client, test_db: Session):
    user_data = {
        "email": f"test{uuid4()}@email.com",
        "password": "mysecretpassword",
        "slack_webhook": "https://hooks.slack.com/abc",
        "phone_number": "+1234567890",
    }
    hash_password = get_password_hash(user_data["password"])
    user = User(
        id=uuid4(),
        name="New User",
        email=user_data["email"],
        password_hash=hash_password,
    )
    test_db.add(user)
    test_db.commit()
    test_db.refresh(user)

    # Login to get access token and set refresh token cookie
    response = client.post(
        "/auth/login",
        data={"username": user_data["email"], "password": user_data["password"]},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 200
    assert "access_token" in response.json()
    assert "refresh_token" in response.cookies
    access_token = response.json()["access_token"]
    refresh_token = response.cookies["refresh_token"]

    # Use refresh token via cookie
    response = client.post(
        "/auth/refresh",
        cookies={"refresh_token": refresh_token},  # Explicitly pass cookie
    )

    assert response.status_code == 200
    assert "access_token" in response.json()
    # Issued within the same second, the new token can equal the old one, so
    # check what it says rather than that it differs.
    new_claims = verify_token(response.json()["access_token"])
    assert new_claims["status"] == "valid"
    assert new_claims["data"]["sub"] == verify_token(access_token)["data"]["sub"]

    # Test missing refresh token
    client.cookies.clear()
    response = client.post("/auth/refresh")
    assert response.status_code == 401
    assert response.json()["detail"] == "Refresh token missing"


# --- Fixes from issue #123 ---------------------------------------------------


def make_user(test_db: Session, email: str, password: str = "Password1") -> User:
    user = User(
        id=uuid4(), name=email, email=email, password_hash=get_password_hash(password)
    )
    test_db.add(user)
    test_db.commit()
    return user


def log_in(client, email: str, password: str = "Password1") -> dict:
    response = client.post(
        "/auth/login", data={"username": email, "password": password}
    )
    assert response.status_code == 200
    return {
        "access": response.json()["access_token"],
        "refresh": response.cookies["refresh_token"],
    }


def refresh(client, refresh_token: str):
    client.cookies.clear()
    return client.post("/auth/refresh", cookies={"refresh_token": refresh_token})


def test_refresh_works_for_every_user_not_only_the_first(client, test_db: Session):
    make_user(test_db, "first@example.com")
    second = make_user(test_db, "second@example.com")
    log_in(client, "first@example.com")
    tokens = log_in(client, "second@example.com")

    response = refresh(client, tokens["refresh"])

    assert response.status_code == 200
    claims = verify_token(response.json()["access_token"])
    assert claims["data"]["sub"] == str(second.id)


def test_logout_revokes_only_your_own_refresh_token(client, test_db: Session):
    make_user(test_db, "first@example.com")
    make_user(test_db, "second@example.com")
    first = log_in(client, "first@example.com")
    second = log_in(client, "second@example.com")

    client.cookies.clear()
    response = client.post(
        "/auth/logout",
        cookies={"refresh_token": second["refresh"]},
        headers={"Authorization": f"Bearer {second['access']}"},
    )
    assert response.status_code == 200

    assert refresh(client, second["refresh"]).status_code == 401
    assert refresh(client, first["refresh"]).status_code == 200


def test_refresh_tokens_are_not_stored_in_plain_text(client, test_db: Session):
    make_user(test_db, "first@example.com")
    tokens = log_in(client, "first@example.com")

    stored = test_db.exec(select(RefreshToken)).one()
    assert tokens["refresh"] not in stored.token_hash


def test_profile_can_be_read_and_updated(client, logged_in_user):
    headers = logged_in_user["headers"]

    response = client.get("/user/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["email"] == "loggedinuser@email.com"

    hook = "https://hooks.slack.com/services/T0/B0/new"
    response = client.patch("/user/me", json={"slack_webhook": hook}, headers=headers)
    assert response.status_code == 200
    assert response.json()["slack_webhook"] == hook


def test_changing_password_follows_the_password_rule(client, logged_in_user):
    response = client.patch(
        "/user/me", json={"password": "short"}, headers=logged_in_user["headers"]
    )
    assert response.status_code == 422


def stored_key(raw: str, **fields) -> APIKey:
    """A key as the database holds it: its hash, never the key."""
    return APIKey(key_hash=hash_refresh_token(raw), prefix=raw[:8], **fields)


def adhoc_check(client, key: str):
    with patch(
        "app.api.v1.routes.ssl.check_ssl_status_task", return_value={"valid": True}
    ):
        return client.get(
            "/ssl-checks",
            params={"url": "https://example.com"},
            headers={"X-API-Key": key},
        )


def test_api_key_with_an_expiry_date_works(client, test_db: Session):
    # The database stores expiry without a timezone, as Postgres returns it.
    in_a_year = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=365)
    test_db.add(stored_key("dated-key", expires_at=in_a_year))
    test_db.commit()

    assert adhoc_check(client, "dated-key").status_code == 200


def test_expired_api_key_is_refused(client, test_db: Session):
    yesterday = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
    test_db.add(stored_key("old-key", expires_at=yesterday))
    test_db.commit()

    assert adhoc_check(client, "old-key").status_code == 401


def test_login_route_in_the_docs_exists():
    from app import app

    schema = app.openapi()["components"]["securitySchemes"]
    flow = next(iter(schema.values()))["flows"]["password"]
    assert flow["tokenUrl"] == "/api/v1/auth/login"


def test_signing_up_needs_only_an_email_and_a_password(client):
    response = client.post(
        "/auth/register", json={"email": "new@example.com", "password": "Password1"}
    )

    assert response.status_code == 201
    assert response.json()["slack_webhook"] is None
