"""Real certificates for tests, made locally with `cryptography`: no network."""

from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import NameOID


def make_certificate(
    key=None,
    names=("shop.example", "www.shop.example"),
    org="Let's Encrypt",
    issuer="E5",
    issued=None,
    days=90,
):
    """A signed certificate valid from `issued` (default: now) for `days`."""
    key = key or ec.generate_private_key(ec.SECP256R1())
    issued = issued or datetime.now(timezone.utc)
    issuer_name = [x509.NameAttribute(NameOID.COMMON_NAME, issuer)]
    if org:
        issuer_name.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, org))
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "shop.example")])
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(x509.Name(issuer_name))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(issued)
        .not_valid_after(issued + timedelta(days=days))
    )
    if names:
        alt = x509.SubjectAlternativeName([x509.DNSName(n) for n in names])
        builder = builder.add_extension(alt, critical=False)
    algorithm = None if isinstance(key, ed25519.Ed25519PrivateKey) else hashes.SHA256()
    return builder.sign(key, algorithm)
