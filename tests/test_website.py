from uuid import UUID, uuid4

from pydantic import HttpUrl
from sqlmodel import Session

from app.api.v1.models import Website


def test_create_website_success(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    payload = {
        "user_id": str(user.id),
        "name": "Example",
        "url": "https://example.com/",
    }
    response = client.post("/websites/", json=payload, headers=headers)
    assert response.status_code == 201

    # Stored in one spelling: no trailing slash (normalize_url)
    assert response.json()["url"] == "https://example.com"

    # Verify DB state
    data = response.json()
    website_in_db = test_db.get(
        Website, UUID(data["id"])
    )  # Convert json str id back to UUID
    assert website_in_db is not None
    assert website_in_db.name == "Example"
    assert str(website_in_db.url) == "https://example.com"


def test_create_website_already_exists(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    existing_website = Website(
        id=uuid4(), name="Existing Website", url="https://example.com", user=user
    )
    test_db.add(existing_website)
    test_db.commit()

    payload = {
        "user_id": str(user.id),
        "name": existing_website.name,
        "url": "https://Example.com/",  # same site, typed differently
    }
    response = client.post("/websites/", json=payload, headers=headers)
    assert response.status_code == 400
    assert "already exists" in response.json()["detail"]


def test_get_all_websites(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    website1 = Website(
        id=uuid4(), name="Website 1", url="https://example.com/", user=user
    )
    website2 = Website(
        id=uuid4(), name="Website 2", url="https://example.org/", user=user
    )
    website3 = Website(
        id=uuid4(), name="Website 3", url="https://example.net/", user=user
    )
    test_db.add_all([website1, website2, website3])
    test_db.commit()
    test_db.refresh(website1)
    test_db.refresh(website2)
    test_db.refresh(website3)

    # Test first page
    response = client.get("/websites/?limit=2", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 2
    assert data["has_next"] is True

    # Test next page
    assert data["next_cursor"]
    response = client.get(
        f"/websites/?limit=2&cursor={data['next_cursor']}", headers=headers
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 1


def test_get_single_website(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    website = Website(
        id=uuid4(), name="Test Website", url="https://example.com/", user=user
    )
    test_db.add(website)
    test_db.commit()
    test_db.refresh(website)

    response = client.get(f"/websites/{website.id}", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(website.id)


def test_update_website(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    normalized_url = HttpUrl("https://example.com")
    website = Website(
        id=uuid4(), name="Test Website", url=str(normalized_url), user=user
    )
    test_db.add(website)
    test_db.commit()
    test_db.refresh(website)

    normalised_updated_url = HttpUrl("https://updated.com")

    payload = {
        "name": "Updated Website",
        "url": str(normalised_updated_url),
        "is_active": False,
    }
    response = client.patch(f"/websites/{website.id}", json=payload, headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Updated Website"
    assert data["url"] == "https://updated.com"
    assert data["is_active"] is False


def test_update_non_existent_website(client, logged_in_user):
    headers = logged_in_user["headers"]

    non_existent_id = uuid4()
    normalised_updated_url = HttpUrl("https://updated.com")
    payload = {
        "name": "Updated Website",
        "url": str(normalised_updated_url),
        "is_active": False,
    }
    response = client.patch(
        f"/websites/{non_existent_id}", json=payload, headers=headers
    )
    assert response.status_code == 404
    assert f"Website with id {non_existent_id} not found" in response.json()["detail"]


def test_delete_website(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    normalized_url = HttpUrl("https://example.com")
    website = Website(
        id=uuid4(), name="Test Website", url=str(normalized_url), user=user
    )
    test_db.add(website)
    test_db.commit()
    test_db.refresh(website)

    response = client.delete(f"/websites/{website.id}", headers=headers)
    assert response.status_code == 204
    assert response.content == b""  # No content expected for 204 No Content

    # Verify the website has been deleted from the database
    deleted_website = test_db.get(Website, website.id)
    assert deleted_website is None


def test_delete_non_existent_website(client, logged_in_user):
    headers = logged_in_user["headers"]

    non_existent_id = uuid4()

    response = client.delete(f"/websites/{non_existent_id}", headers=headers)
    assert response.status_code == 404
    assert f"Website with id {non_existent_id} not found" in response.json()["detail"]


def test_get_all_uptime_logs_success(client, logged_in_user, test_uptime_logs):
    headers = logged_in_user["headers"]

    website_id = test_uptime_logs[0].website_id
    response = client.get(f"/websites/{website_id}/uptime-logs", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == len(test_uptime_logs)
    assert data["has_next"] is False


def test_get_uptime_logs_filtered_is_up_true(client, logged_in_user, test_uptime_logs):
    headers = logged_in_user["headers"]

    website_id = test_uptime_logs[0].website_id
    response = client.get(
        f"/websites/{website_id}/uptime-logs?is_up=true", headers=headers
    )
    assert response.status_code == 200
    logs = response.json()["data"]
    assert len(logs) == 2
    assert all(log["is_up"] is True for log in logs)


def test_get_uptime_logs_filtered_is_up_false(client, logged_in_user, test_uptime_logs):
    headers = logged_in_user["headers"]

    website_id = test_uptime_logs[0].website_id
    response = client.get(
        f"/websites/{website_id}/uptime-logs?is_up=false", headers=headers
    )
    assert response.status_code == 200
    logs = response.json()["data"]
    assert len(logs) == 1
    assert all(log["is_up"] is False for log in logs)


def test_get_uptime_logs_with_limit(client, logged_in_user, test_uptime_logs):
    headers = logged_in_user["headers"]

    website_id = test_uptime_logs[0].website_id
    response = client.get(
        f"/websites/{website_id}/uptime-logs?limit=2", headers=headers
    )
    assert response.status_code == 200
    logs = response.json()
    assert len(logs["data"]) == 2
    assert logs["has_next"] is True


def test_get_uptime_logs_after_timestamp(client, logged_in_user, test_uptime_logs):
    headers = logged_in_user["headers"]

    # Pick the timestamp of the first log
    after_timestamp = test_uptime_logs[0].timestamp.isoformat()
    website_id = test_uptime_logs[0].website_id
    response = client.get(
        f"/websites/{website_id}/uptime-logs?after={after_timestamp}", headers=headers
    )
    assert response.status_code == 200
    logs = response.json()["data"]
    assert len(logs) == 2
    assert all(log["timestamp"] > after_timestamp for log in logs)


def test_get_logs_for_non_existent_website(client, logged_in_user):
    headers = logged_in_user["headers"]

    non_existent_uuid = uuid4()
    response = client.get(f"/websites/{non_existent_uuid}/uptime-logs", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Website not found"


def test_search_website_success(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    website1 = Website(
        id=uuid4(), name="Test Website 1", url="https://example.com/", user=user
    )
    website2 = Website(
        id=uuid4(), name="Test Website 2", url="https://example.org/", user=user
    )
    test_db.add_all([website1, website2])
    test_db.commit()

    response = client.get("/websites/search?q=Test", headers=headers)

    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 2
    assert data["has_next"] is False


def test_search_website_paginated(client, test_db: Session, logged_in_user):
    user = logged_in_user["user"]
    headers = logged_in_user["headers"]

    website1 = Website(
        id=uuid4(), name="Test Website 1", url="https://example.com/", user=user
    )
    website2 = Website(
        id=uuid4(), name="Test Website 2", url="https://example.org/", user=user
    )
    website3 = Website(
        id=uuid4(), name="Test Website 3", url="https://example.net/", user=user
    )
    test_db.add_all([website1, website2, website3])
    test_db.commit()

    response = client.get("/websites/search?q=Test&limit=2", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 2
    assert data["has_next"] is True

    # Test next page
    response = client.get(
        f"/websites/search?q=Test&cursor={data['next_cursor']}&limit=2", headers=headers
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 1


def test_a_website_can_be_added_without_a_user_id(client, logged_in_user):
    """The owner is always the signed-in user, so clients needn't send one."""
    response = client.post(
        "/websites/",
        json={"name": "Shop", "url": "https://shop.example"},
        headers=logged_in_user["headers"],
    )

    assert response.status_code == 201
    assert response.json()["user_id"] == str(logged_in_user["user"].id)


def test_a_site_with_no_matching_checks_has_an_empty_list(
    client, test_db, logged_in_user
):
    """No failed checks is good news, not "not found"."""
    site = Website(
        user_id=logged_in_user["user"].id, name="Calm", url="https://calm.example"
    )
    test_db.add(site)
    test_db.commit()

    for path in ("uptime-logs?is_up=false", "ssl-logs"):
        response = client.get(
            f"/websites/{site.id}/{path}", headers=logged_in_user["headers"]
        )
        assert response.status_code == 200, path
        assert response.json()["data"] == [], path
        assert response.json()["has_next"] is False, path
