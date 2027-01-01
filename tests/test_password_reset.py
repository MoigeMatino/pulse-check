from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select

from app import password_reset
from app.api.v1.models import PasswordReset, RefreshToken
from app.core.config import Settings
from tests.conftest import TestSessionLocal
from tests.test_isolation import make_user

APP = "https://pulse.example"
NEW = "NewPassword9"


@pytest.fixture
def sent(monkeypatch, test_db):
    """Reset emails, caught: (to, subject, body). The work after the answer uses
    the test database, and the app's address is set."""
    emails: list[tuple[str, str, str]] = []
    monkeypatch.setattr(password_reset, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(password_reset, "app_url", lambda: APP)
    monkeypatch.setattr(
        password_reset,
        "send_email",
        lambda to, subject, body: emails.append((to, subject, body)),
    )
    return emails


def ask(client, email):
    return client.post("/auth/password-reset", json={"email": email})


def token_from(email_body: str) -> str:
    return email_body.split("#reset=")[1].split()[0]


def login(client, email, password):
    return client.post("/auth/login", data={"username": email, "password": password})


# --- asking for a link ------------------------------------------------------------


def test_the_answer_is_the_same_with_or_without_an_account(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    known, unknown = ask(client, "owner@example.com"), ask(client, "nobody@example.com")
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json() == {"detail": password_reset.ANSWER}
    assert [to for to, _, _ in sent] == ["owner@example.com"]


def test_the_link_uses_the_apps_address_and_a_fragment(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    ask(client, "owner@example.com")
    _, subject, body = sent[0]
    assert subject == "Choose a new PulseCheck password"
    assert f"{APP}/#reset=" in body and "works once, for 30 minutes" in body


def test_the_host_header_never_chooses_the_link(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    client.post(
        "/auth/password-reset",
        json={"email": "owner@example.com"},
        headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example"},
    )
    assert "evil.example" not in sent[0][2]


def test_only_the_tokens_hash_is_stored(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    ask(client, "owner@example.com")
    token = token_from(sent[0][2])
    stored = test_db.exec(select(PasswordReset)).one()
    assert stored.token_hash == password_reset.token_hash(token) != token
    assert len(token) >= 40


def test_capitals_in_the_email_do_not_matter(client, test_db, sent):
    make_user(test_db, "Owner@Example.com")
    ask(client, " owner@EXAMPLE.com")
    assert [to for to, _, _ in sent] == ["Owner@Example.com"]


def test_at_most_three_emails_an_hour(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    for _ in range(5):
        assert ask(client, "owner@example.com").status_code == 202
    assert len(sent) == 3


def test_without_an_app_address_nothing_is_sent(client, test_db, sent, monkeypatch):
    monkeypatch.setattr(password_reset, "app_url", lambda: None)
    make_user(test_db, "owner@example.com")
    assert ask(client, "owner@example.com").status_code == 202
    assert sent == []


def test_a_failed_send_still_answers_the_same(client, test_db, sent, monkeypatch):
    def broken(*args):
        raise OSError("SMTP down")

    monkeypatch.setattr(password_reset, "send_email", broken)
    make_user(test_db, "owner@example.com")
    assert ask(client, "owner@example.com").json() == {"detail": password_reset.ANSWER}


@pytest.mark.parametrize(
    "app_url, render_url, expected",
    [
        (None, "https://pc.onrender.com", "https://pc.onrender.com"),
        ("https://mine.example/", "https://pc.onrender.com", "https://mine.example"),
        (None, None, None),
    ],
)
def test_the_apps_address_comes_from_settings(
    monkeypatch, app_url, render_url, expected
):
    settings = Settings(
        secret_key="t",
        encryption_algo="HS256",
        app_url=app_url,
        render_external_url=render_url,
    )
    monkeypatch.setattr(password_reset, "get_settings", lambda: settings)
    assert password_reset.app_url() == expected


# --- using the link ---------------------------------------------------------------


def reset_token(client, test_db, sent, email="owner@example.com"):
    ask(client, email)
    return token_from(sent[-1][2])


def confirm(client, token, password=NEW):
    return client.post(
        "/auth/password-reset/confirm", json={"token": token, "password": password}
    )


def test_the_new_password_works_and_the_old_one_does_not(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    answer = confirm(client, reset_token(client, test_db, sent))
    assert answer.status_code == 200
    assert login(client, "owner@example.com", NEW).status_code == 200
    assert login(client, "owner@example.com", "Password1").status_code == 401


def test_a_link_works_once(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    token = reset_token(client, test_db, sent)
    assert confirm(client, token).status_code == 200
    again = confirm(client, token, "Another1Password")
    assert again.status_code == 400 and again.json()["detail"] == password_reset.SPENT


def test_a_link_expires_after_30_minutes(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    token = reset_token(client, test_db, sent)
    later = datetime.now(timezone.utc) + timedelta(minutes=31)
    with pytest.raises(password_reset.Spent):
        password_reset.finish(test_db, token, NEW, now=later)


def test_an_unknown_token_is_refused(client, test_db, sent):
    answer = confirm(client, "x" * 43)
    assert answer.status_code == 400 and answer.json()["detail"] == password_reset.SPENT


def test_using_a_link_cancels_the_others_and_ends_sessions(client, test_db, sent):
    user = make_user(test_db, "owner@example.com")
    first = reset_token(client, test_db, sent)
    second = reset_token(client, test_db, sent)
    login(client, "owner@example.com", "Password1")  # a session to end
    assert test_db.exec(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    ).all()
    assert confirm(client, second).status_code == 200
    assert confirm(client, first, "Another1Password").status_code == 400
    assert not test_db.exec(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    ).all()


def test_a_weak_password_is_refused_and_the_link_still_works(client, test_db, sent):
    make_user(test_db, "owner@example.com")
    token = reset_token(client, test_db, sent)
    assert confirm(client, token, "weak").status_code == 422
    assert confirm(client, token).status_code == 200


# --- emails are one person whatever the capitals ------------------------------------


def test_sign_in_ignores_capitals(client, test_db):
    make_user(test_db, "owner@example.com")
    assert login(client, "Owner@Example.COM", "Password1").status_code == 200


def test_sign_up_refuses_the_same_email_in_other_capitals(client, test_db):
    make_user(test_db, "owner@example.com")
    answer = client.post(
        "/auth/register", json={"email": "OWNER@example.com", "password": "Password1"}
    )
    assert answer.status_code == 400
