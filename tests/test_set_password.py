import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.api.v1.models import RefreshToken, User
from app.auth import verify_password
from scripts.set_password import Refused, set_password
from tests.test_isolation import make_user

NEW = "NewPassword9"


def session_for(test_db: Session, user: User) -> None:
    test_db.add(
        RefreshToken(
            user_id=user.id,
            token_hash="x" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
    )
    test_db.commit()


def test_the_new_password_signs_in_and_the_old_one_does_not(client, test_db):
    make_user(test_db, "owner@example.com")
    set_password(test_db, "owner@example.com", NEW)
    login = {"username": "owner@example.com"}
    assert (
        client.post("/auth/login", data={**login, "password": NEW}).status_code == 200
    )
    old = client.post("/auth/login", data={**login, "password": "Password1"})
    assert old.status_code == 401


def test_the_hash_is_one_the_app_accepts(test_db):
    user = make_user(test_db, "owner@example.com")
    set_password(test_db, "owner@example.com", NEW)
    test_db.refresh(user)
    assert verify_password(NEW, user.password_hash)
    assert NEW not in user.password_hash


def test_capitals_and_spaces_in_the_email_do_not_matter(test_db):
    user = make_user(test_db, "Owner@Example.com")
    account, _ = set_password(test_db, "  owner@EXAMPLE.com ", NEW)
    assert account == "Owner@Example.com"
    test_db.refresh(user)
    assert verify_password(NEW, user.password_hash)


def test_sessions_are_ended_for_that_account_only(test_db):
    owner = make_user(test_db, "owner@example.com")
    other = make_user(test_db, "other@example.com")
    session_for(test_db, owner)
    session_for(test_db, owner)
    session_for(test_db, other)
    assert set_password(test_db, "owner@example.com", NEW) == ("owner@example.com", 2)
    left = test_db.exec(select(RefreshToken)).all()
    assert [t.user_id for t in left] == [other.id]


def test_an_unknown_email_changes_nothing(test_db):
    user = make_user(test_db, "owner@example.com")
    with pytest.raises(Refused, match="No account has that email"):
        set_password(test_db, "someone@example.com", NEW)
    test_db.refresh(user)
    assert verify_password("Password1", user.password_hash)


@pytest.mark.parametrize("weak", ["short1A", "alllowercase1", "NoDigitsHere"])
def test_a_weak_password_is_refused(test_db, weak):
    user = make_user(test_db, "owner@example.com")
    with pytest.raises(Refused, match="at least 8 characters"):
        set_password(test_db, "owner@example.com", weak)
    test_db.refresh(user)
    assert verify_password("Password1", user.password_hash)


def test_two_accounts_differing_only_in_capitals_are_not_guessed_between(test_db):
    make_user(test_db, "owner@example.com")
    make_user(test_db, "OWNER@example.com")
    with pytest.raises(Refused, match="More than one account"):
        set_password(test_db, "owner@example.com", NEW)


def test_the_script_prints_nothing_secret(test_db, monkeypatch, capsys):
    import scripts.set_password as script

    make_user(test_db, "owner@example.com")
    secret_url = "postgresql://u:db-secret@host/db"
    answers = iter([NEW, NEW])
    monkeypatch.setenv("DATABASE_URL", secret_url)
    monkeypatch.setattr("builtins.input", lambda prompt: "owner@example.com")
    monkeypatch.setattr(script.getpass, "getpass", lambda prompt: next(answers))
    monkeypatch.setattr(script, "create_engine", lambda url, echo: test_db.get_bind())
    monkeypatch.setattr(script, "Session", lambda engine: _Same(test_db))
    assert script.main() == 0
    out = capsys.readouterr()
    assert "Password set for owner@example.com" in out.out
    for secret in (NEW, "db-secret", "$2b$"):
        assert secret not in out.out + out.err


def test_different_passwords_change_nothing(test_db, monkeypatch, capsys):
    import scripts.set_password as script

    user = make_user(test_db, "owner@example.com")
    answers = iter([NEW, NEW + "x"])
    monkeypatch.setenv("DATABASE_URL", "sqlite:///never-opened.db")
    monkeypatch.setattr("builtins.input", lambda prompt: "owner@example.com")
    monkeypatch.setattr(script.getpass, "getpass", lambda prompt: next(answers))
    assert script.main() == 1
    assert "differ" in capsys.readouterr().out
    test_db.refresh(user)
    assert verify_password("Password1", user.password_hash)


def test_the_address_is_asked_for_when_not_set(test_db, monkeypatch):
    import scripts.set_password as script

    make_user(test_db, "owner@example.com")
    answers = iter(["postgresql://typed/at-the-prompt", NEW, NEW])
    used = []
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: "owner@example.com")
    monkeypatch.setattr(script.getpass, "getpass", lambda prompt: next(answers))
    monkeypatch.setattr(
        script,
        "create_engine",
        lambda url, echo: used.append(url) or test_db.get_bind(),
    )
    monkeypatch.setattr(script, "Session", lambda engine: _Same(test_db))
    assert script.main() == 0
    assert used == ["postgresql://typed/at-the-prompt"]


def test_the_environment_is_left_as_it_was(monkeypatch):
    import scripts.set_password as script

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SECRET_KEY", "real-key")
    before = dict(os.environ)
    with script.app_importable("postgresql://x/y"):
        assert os.environ["DATABASE_URL"] == "postgresql://x/y"
        assert os.environ["SECRET_KEY"] == "real-key"  # a real value is kept
    assert dict(os.environ) == before


class _Same:
    """The test's session, used as a context manager without closing it."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        return False
