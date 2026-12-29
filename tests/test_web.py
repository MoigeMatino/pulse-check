"""The dashboard page is served by the app, with its security headers."""

from app import PAGE_SECURITY_HEADERS


def test_the_page_is_served_at_the_root(client):
    response = client.get("http://testserver/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert '<script type="module" src="app.js">' in response.text


def test_scripts_are_served_as_javascript(client):
    response = client.get("http://testserver/app.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_the_page_may_only_run_its_own_scripts(client):
    response = client.get("http://testserver/")

    policy = response.headers["content-security-policy"]
    assert "script-src 'self';" in policy
    assert "unsafe-inline" not in policy.split("script-src")[1].split(";")[0]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_the_api_and_its_docs_keep_their_own_rules(client):
    api = client.get("http://testserver/api/v1/dashboard")
    docs = client.get("http://testserver/docs")

    assert api.status_code == 401  # still the API, not the page
    assert "content-security-policy" not in api.headers
    assert docs.status_code == 200
    assert "content-security-policy" not in docs.headers


def test_the_policy_allows_the_fonts_the_page_uses(client):
    page = client.get("http://testserver/").text
    policy = PAGE_SECURITY_HEADERS["Content-Security-Policy"]

    assert "https://fonts.googleapis.com" in page
    assert "https://fonts.googleapis.com" in policy
    assert "font-src https://fonts.gstatic.com" in policy
