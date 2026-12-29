"""Refuse to check addresses inside private networks.

PulseCheck connects to whatever address a user gives it. Without this guard,
a user could point a check at the server's own network: its database, Redis,
or a cloud metadata service (169.254.169.254) that hands out credentials.
This is called server-side request forgery (SSRF).

The guard resolves the host name and refuses it if any address it points to
is not on the public internet. It runs when a site is added or changed, and
again before every check, because DNS can change after a site is added.
"""

import ipaddress
import socket


class BlockedAddressError(ValueError):
    """The host points to a private, loopback, link-local or reserved address."""


def resolve(host: str) -> list[str]:
    """Every address the host name points to. Tests replace this function."""
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])  # drop an IPv6 zone id
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 is 127.0.0.1
    return ip.is_global and not ip.is_multicast


def public_addresses(host: str) -> list[str]:
    """Resolve the host and return its addresses, or refuse it.

    One private address is enough to refuse: a host name can point to a
    public and a private address at once, and the connection may use either.
    Raises socket.gaierror if the name does not resolve.
    """
    addresses = resolve(host)
    if not addresses or not all(is_public(a) for a in addresses):
        raise BlockedAddressError(
            f"{host} points to a private or reserved address, "
            "which PulseCheck does not check"
        )
    return addresses


def refuse_private_url(url: str) -> None:
    """For the API: refuse a URL whose host is private, before saving it.

    A name that does not resolve right now is allowed: the site may be down
    or not yet in DNS, and the checks will record that. They also run the
    guard again before every check.
    """
    from urllib.parse import urlsplit

    host = urlsplit(str(url)).hostname or ""
    try:
        public_addresses(host)
    except socket.gaierror:
        return
