"""What a certificate check keeps about the certificate (#206).

The certificates are made here with `cryptography`: no network, no real site."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from sqlmodel import Session, select

from app.api.v1.models import SSLLog, User, Website
from app.tasks.ssl_checker import (
    MAX_NAMES,
    Certificate,
    check_ssl_status_task,
    describe,
)
from tests.certificates import make_certificate as made


def make_certificate(
    key=None, names=("shop.example", "www.shop.example"), org="Let's Encrypt"
):
    return made(key, names, org, issued=ISSUED)


ISSUED = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def website(test_db: Session) -> Website:
    user = User(id=uuid4(), email="owner@example.com", password_hash="x")
    site = Website(id=uuid4(), user_id=user.id, name="Shop", url="https://shop.example")
    test_db.add_all([user, site])
    test_db.commit()
    return site


def test_a_certificate_is_described_in_the_words_people_use():
    found = describe(make_certificate(), "TLSv1.3")
    assert found == Certificate(
        expiry=ISSUED + timedelta(days=90),
        issuer="E5",
        issued=ISSUED,
        issuer_org="Let's Encrypt",
        key="ECDSA P-256",
        names="shop.example, www.shop.example",
        tls_version="TLSv1.3",
    )


def test_keys_are_named_by_kind_and_size():
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert describe(make_certificate(rsa_key), None).key == "RSA 2048"
    p384 = ec.generate_private_key(ec.SECP384R1())
    assert describe(make_certificate(p384), None).key == "ECDSA P-384"
    ed = ed25519.Ed25519PrivateKey.generate()
    assert describe(make_certificate(ed), None).key == "Ed25519"


def test_missing_parts_are_none_and_long_name_lists_are_cut():
    bare = describe(make_certificate(names=(), org=None), None)
    assert (bare.names, bare.issuer_org, bare.tls_version) == (None, None, None)
    many = [f"s{i}.shop.example" for i in range(50)]
    assert (
        len(describe(make_certificate(names=many), None).names.split(", ")) == MAX_NAMES
    )


def test_a_check_keeps_the_details_with_the_expiry(test_db, website):
    found = describe(make_certificate(), "TLSv1.2")
    with patch("app.tasks.ssl_checker.read_certificate", return_value=found):
        result = check_ssl_status_task.run(website.url, str(website.id))

    assert result["valid"] is True and result["issuer"] == "E5"
    [log] = test_db.exec(select(SSLLog)).all()
    assert (log.issuer, log.issuer_org, log.key, log.tls_version) == (
        "E5",
        "Let's Encrypt",
        "ECDSA P-256",
        "TLSv1.2",
    )
    assert log.names == "shop.example, www.shop.example"
    assert log.valid_from.replace(tzinfo=timezone.utc) == ISSUED


def test_a_failed_check_keeps_no_details(test_db, website):
    with patch(
        "app.tasks.ssl_checker.read_certificate", side_effect=Exception("expired")
    ):
        check_ssl_status_task.run(website.url, str(website.id))
    [log] = test_db.exec(select(SSLLog)).all()
    assert log.is_valid is False
    assert (log.valid_from, log.key, log.names, log.tls_version) == (
        None,
        None,
        None,
        None,
    )
