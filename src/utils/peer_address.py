"""Whether an address may be the address of a peer that comes from a ledger.

One rule for the two sides of the locators of Ergo (issue #732): the node does not publish
an address that this function refuses, and a reader does not try it.
"""
import ipaddress
import socket

# Names that only mean something inside a network of their own.
_LOCAL_NAME_SUFFIXES = (
    ".local", ".localhost", ".localdomain", ".internal", ".lan", ".home", ".corp",
    ".private", ".home.arpa",
)


def acceptable_address(host: str) -> bool:
    """Whether ``host`` may be an address of a peer that comes from a ledger.

    An IP literal must be public, also an IPv4 address inside an IPv6 one (NAT64,
    IPv4-compatible, 6to4: ``source_download.is_public_address``). A ``.onion`` name is
    accepted. A DNS name is accepted unless it is plainly local (one label, or a suffix of
    a local network), or unless the resolver reads it as an IPv4 address in a short or
    numeric form (``127.1``, ``0x7f.1``, ``10.1``): ``ipaddress`` does not, but
    ``getaddrinfo`` does.
    """
    from src.core_services.source_download import is_public_address
    from src.routing import registry as routing

    name = str(host or "").strip().lower().rstrip(".")
    if not name:
        return False
    try:
        ipaddress.ip_address(name.split("%")[0])
    except ValueError:
        pass
    else:
        return is_public_address(name)
    if routing.routed_host(name):
        return True
    try:
        socket.inet_aton(name)
    except OSError:
        pass
    else:
        return False
    return "." in name and not name.endswith(_LOCAL_NAME_SUFFIXES)
