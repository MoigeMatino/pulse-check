"""GET /checks: the checks in one slice of a graph, for a snapshot (#218)."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.api.v1.models import UptimeLog, User, Website

T0 = datetime(2026, 12, 29, 13, 30, tzinfo=timezone.utc)


def add_site(db, user, name="shop"):
    site = Website(
        id=uuid4(), user_id=user.id, name=name, url=f"https://{name}.example"
    )
    db.add(site)
    db.commit()
    return site


def add_check(db, site, at, ok=True, refused=False, **fields):
    db.add(
        UptimeLog(
            website_id=site.id,
            timestamp=at.replace(tzinfo=None),  # stored as UTC without a zone
            is_up=ok,
            refused=refused,
            response_time=120 if ok else None,
            status_code=200 if ok else (403 if refused else 503),
            error_message=None if ok else "Answered with HTTP 503",
            **fields,
        )
    )
    db.commit()


def window(start=T0, minutes=30, **params):
    end = start + timedelta(minutes=minutes)
    return {"start": start.isoformat(), "end": end.isoformat(), **params}


def test_a_slice_lists_its_checks_oldest_first_with_where_the_time_went(
    client, test_db, logged_in_user
):
    site = add_site(test_db, logged_in_user["user"])
    add_check(
        test_db,
        site,
        T0 + timedelta(minutes=6),
        connect_ms=18,
        tls_ms=26,
        wait_ms=70,
        download_ms=6,
    )
    add_check(test_db, site, T0 + timedelta(minutes=1), ok=False)
    add_check(test_db, site, T0 - timedelta(minutes=1))  # before the slice
    add_check(test_db, site, T0 + timedelta(minutes=30))  # the next slice starts here

    body = client.get(
        "/checks", params=window(), headers=logged_in_user["headers"]
    ).json()

    assert body["truncated"] is False
    assert [c["is_up"] for c in body["checks"]] == [False, True]
    assert body["checks"][0]["error_message"] == "Answered with HTTP 503"
    assert body["checks"][1] | {"timestamp": None} == {
        "website_id": str(site.id),
        "timestamp": None,
        "is_up": True,
        "refused": False,
        "status_code": 200,
        "response_time": 120,
        "error_message": None,
        "connect_ms": 18,
        "tls_ms": 26,
        "wait_ms": 70,
        "download_ms": 6,
    }


def test_only_your_own_sites(client, test_db, logged_in_user):
    mine = add_site(test_db, logged_in_user["user"], "mine")
    stranger = User(id=uuid4(), email="someone@example.com", password_hash="x")
    test_db.add(stranger)
    test_db.commit()
    theirs = add_site(test_db, stranger, "theirs")
    add_check(test_db, mine, T0 + timedelta(minutes=1))
    add_check(test_db, theirs, T0 + timedelta(minutes=2))

    body = client.get(
        "/checks", params=window(), headers=logged_in_user["headers"]
    ).json()
    assert [c["website_id"] for c in body["checks"]] == [str(mine.id)]

    # Asking for their site by id is the same as a site that doesn't exist.
    response = client.get(
        "/checks",
        params=window(website_id=str(theirs.id)),
        headers=logged_in_user["headers"],
    )
    assert response.status_code == 404


def test_one_site_and_only_failures(client, test_db, logged_in_user):
    shop = add_site(test_db, logged_in_user["user"], "shop")
    blog = add_site(test_db, logged_in_user["user"], "blog")
    add_check(test_db, shop, T0 + timedelta(minutes=1), ok=False)
    add_check(test_db, blog, T0 + timedelta(minutes=2), ok=False)
    add_check(test_db, blog, T0 + timedelta(minutes=3))
    # A refusal isn't a failure: neither up nor down.
    add_check(test_db, blog, T0 + timedelta(minutes=4), ok=False, refused=True)

    body = client.get(
        "/checks",
        params=window(website_id=str(blog.id), failed="true"),
        headers=logged_in_user["headers"],
    ).json()
    assert [(c["website_id"], c["is_up"], c["refused"]) for c in body["checks"]] == [
        (str(blog.id), False, False)
    ]


@pytest.mark.parametrize(
    "params,detail",
    [
        (window(minutes=12 * 60 + 1), "A snapshot covers at most 12 hours"),
        (window(minutes=0), "end must be after start"),
    ],
)
def test_a_snapshot_is_one_slice_not_a_history(client, logged_in_user, params, detail):
    response = client.get("/checks", params=params, headers=logged_in_user["headers"])
    assert response.status_code == 422
    assert response.json()["detail"] == detail


def test_too_many_checks_says_so(client, test_db, logged_in_user, monkeypatch):
    monkeypatch.setattr("app.api.v1.routes.dashboard.SNAPSHOT_MAX_CHECKS", 2)
    site = add_site(test_db, logged_in_user["user"])
    for minute in (1, 2, 3):
        add_check(test_db, site, T0 + timedelta(minutes=minute))
    body = client.get(
        "/checks", params=window(), headers=logged_in_user["headers"]
    ).json()
    assert len(body["checks"]) == 2
    assert body["truncated"] is True


def test_signed_out_gets_nothing(client):
    assert client.get("/checks", params=window()).status_code == 401
