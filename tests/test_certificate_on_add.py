"""A site's certificate is checked as soon as it's added, not at the next daily run."""


def add(client, headers, url, **extra):
    response = client.post(
        "/websites/", json={"name": "Site", "url": url, **extra}, headers=headers
    )
    assert response.status_code == 201
    return response.json()


def test_adding_an_https_site_checks_its_certificate(
    client, logged_in_user, certificate_checks
):
    site = add(client, logged_in_user["headers"], "https://example.com")
    assert certificate_checks == [("https://example.com", site["id"])]


def test_an_http_site_has_no_certificate_to_check(
    client, logged_in_user, certificate_checks
):
    add(client, logged_in_user["headers"], "http://example.com")
    assert certificate_checks == []


def test_a_site_added_with_certificate_checks_off_is_left_alone(
    client, logged_in_user, certificate_checks
):
    add(
        client,
        logged_in_user["headers"],
        "https://example.com",
        ssl_check_enabled=False,
    )
    assert certificate_checks == []


def test_switching_certificate_checks_back_on_checks_at_once(
    client, logged_in_user, certificate_checks
):
    headers = logged_in_user["headers"]
    site = add(client, headers, "https://example.com", ssl_check_enabled=False)
    response = client.patch(
        f"/websites/{site['id']}", json={"ssl_check_enabled": True}, headers=headers
    )
    assert response.status_code == 200
    assert certificate_checks == [("https://example.com", site["id"])]


def test_resuming_a_paused_site_checks_at_once(
    client, logged_in_user, certificate_checks
):
    headers = logged_in_user["headers"]
    site = add(client, headers, "https://example.com")
    client.patch(f"/websites/{site['id']}", json={"is_active": False}, headers=headers)
    certificate_checks.clear()
    client.patch(f"/websites/{site['id']}", json={"is_active": True}, headers=headers)
    assert certificate_checks == [("https://example.com", site["id"])]


def test_pausing_or_renaming_starts_no_check(
    client, logged_in_user, certificate_checks
):
    headers = logged_in_user["headers"]
    site = add(client, headers, "https://example.com")
    certificate_checks.clear()
    client.patch(f"/websites/{site['id']}", json={"name": "Renamed"}, headers=headers)
    client.patch(f"/websites/{site['id']}", json={"is_active": False}, headers=headers)
    assert certificate_checks == []


def test_a_new_address_is_checked_at_once(client, logged_in_user, certificate_checks):
    headers = logged_in_user["headers"]
    site = add(client, headers, "https://example.com")
    certificate_checks.clear()
    response = client.patch(
        f"/websites/{site['id']}", json={"url": "https://example.org"}, headers=headers
    )
    assert response.status_code == 200
    assert certificate_checks == [("https://example.org", site["id"])]
