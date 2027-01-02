"""Whether an address may be the address of a peer that comes from a ledger.

One rule for the two sides of the locators of Ergo (issue #732): the node does not publish
an address that ``acceptable_address`` refuses, and a reader does not try it. A reader also
resolves a DNS name before it connects (``address_to_connect``, issue #790).
"""
import ipaddress
import socket
import threading
import time
from typing import List, Optional

# The longest time for the lookup of one name, in seconds.
LOOKUP_TIMEOUT_SECONDS = 5.0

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

    This function asks no DNS, so a name that it accepts can resolve to an address that is
    not public: see :func:`address_to_connect`.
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


def _lookup(name: str, timeout: float) -> List[str]:
    """The addresses of ``name``, or an empty list if it does not resolve in ``timeout``.

    ``getaddrinfo`` has no timeout, so it runs on a thread. A lookup that is late ends on
    its own, at the timeout of the resolver of the system, and its answer is not used.
    """
    answers: List[str] = []

    def run():
        try:
            infos = socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):  # UnicodeError: a label that is not valid.
            return
        answers.extend(info[4][0] for info in infos)

    thread = threading.Thread(target=run, name="peer-name-lookup", daemon=True)
    thread.start()
    thread.join(max(0.0, timeout))
    return [] if thread.is_alive() else answers


def address_to_connect(host: str, deadline: Optional[float] = None) -> Optional[str]:
    """The address with which a reader connects to ``host``, or None to refuse it.

    An address that :func:`acceptable_address` refuses is refused. An IP literal and a
    ``.onion`` name are given back as they are. A DNS name is resolved, and each answer
    must be public. The first answer is given back: the caller connects to it and not to
    the name, so a DNS that changes its answer cannot send the connection elsewhere. A name
    that does not resolve is refused, also when the lookup takes more than
    ``LOOKUP_TIMEOUT_SECONDS`` or passes ``deadline`` (a ``time.monotonic()`` value).

    In hidden mode the node resolves no name: a Tor exit does, or the connection is
    refused (``routing.registry.backend_for_host``). The name is given back.
    """
    from src.core_services.source_download import is_public_address
    from src.routing import registry as routing

    if not acceptable_address(host):
        return None
    name = str(host).strip()
    try:
        ipaddress.ip_address(name.split("%")[0])
        return name
    except ValueError:
        pass
    if routing.backend_for_host(name) is not routing.CLEARNET:
        return name
    timeout = LOOKUP_TIMEOUT_SECONDS
    if deadline is not None:
        timeout = min(timeout, deadline - time.monotonic())
    if timeout <= 0:
        return None
    answers = _lookup(name, timeout)
    if not answers or not all(is_public_address(answer) for answer in answers):
        return None
    return answers[0]
