"""A DNS name in a locator, or in the ``Peer`` that it gives (issue #790): the reader
resolves the name and refuses it if one answer is not public. No test asks a real DNS."""
import socket
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tests.config_bootstrap import load_example_config
load_example_config()

from src.manager import ledger_discovery as discovery
from src.reputation_system.contracts.ergo import locator, peers as ergo_peers
from src.utils import peer_address

NAME = "node.example.com"


def resolver(*answers, error=None):
    """A ``getaddrinfo`` that gives ``answers`` for each name, and keeps the names."""
    asked = []

    def getaddrinfo(host, port, *args, **kwargs):
        asked.append(host)
        if error is not None:
            raise error
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 0))
                for a in answers]

    getaddrinfo.asked = asked
    return getaddrinfo


def connect_to(host, getaddrinfo, deadline=None):
    """The targets that ``fetch_peer`` connects to for a locator of ``host``."""
    targets = []

    def channel(target, timeout=None):
        targets.append(target)
        raise ConnectionError("no node here")

    found = locator.Locator(host, tuple(locator.path_for_host(host)), 40001)
    with patch.object(socket, "getaddrinfo", getaddrinfo), \
            patch("src.identity.grpc_transport.channel_and_peer_id", side_effect=channel):
        with pytest.raises(Exception):
            ergo_peers.fetch_peer(found, b"key", deadline=deadline)
    return targets


# ----- the connection of the reader -------------------------------------------------------

@pytest.mark.parametrize("answers", [
    ("127.0.0.1",), ("10.0.0.7",), ("169.254.169.254",), ("::1",), ("fd00::1",),
    ("::ffff:127.0.0.1",), ("64:ff9b::7f00:1",),
    ("8.8.8.8", "127.0.0.1"), ("2001:4860:4860::8888", "::1"),
])
def test_a_name_with_an_answer_that_is_not_public_gets_no_connection(answers):
    assert connect_to(NAME, resolver(*answers)) == []


@pytest.mark.parametrize("answers, target", [
    (("8.8.8.8",), "8.8.8.8:40001"),
    (("2001:4860:4860::8888", "8.8.8.8"), "[2001:4860:4860::8888]:40001"),
])
def test_the_connection_goes_to_the_address_that_was_checked(answers, target):
    # One lookup, and a connection to its answer: a second answer of the DNS (rebinding)
    # has no effect.
    lookup = resolver(*answers)
    assert connect_to(NAME, lookup) == [target]
    assert lookup.asked == [NAME]


@pytest.mark.parametrize("error", [
    socket.gaierror("no such name"), UnicodeError("label too long"),
])
def test_a_name_that_does_not_resolve_gets_no_connection(error):
    assert connect_to(NAME, resolver(error=error)) == []
    assert connect_to(NAME, resolver()) == []


def test_a_lookup_that_hangs_ends_at_the_deadline():
    release = threading.Event()

    def hangs(*args, **kwargs):
        release.wait(30)
        return []

    start = time.monotonic()
    try:
        assert connect_to(NAME, hangs, deadline=start + 0.3) == []
    finally:
        release.set()
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("host, target", [
    ("8.8.8.8", "8.8.8.8:40001"), ("a" * 56 + ".onion", "a" * 56 + ".onion:40001"),
])
def test_an_address_and_an_onion_name_ask_no_dns(host, target):
    lookup = resolver("127.0.0.1")
    assert connect_to(host, lookup) == [target]
    assert lookup.asked == []


def test_a_hidden_node_does_not_ask_the_local_resolver():
    # The Tor exit resolves the name. A lookup here would show the name to the local DNS.
    lookup = resolver("127.0.0.1")
    with patch("src.routing.registry.hidden_mode", return_value=True):
        assert connect_to(NAME, lookup) == [f"{NAME}:40001"]
    assert lookup.asked == []


# ----- the addresses of the Peer that it gives --------------------------------------------

def _claim_is_acceptable(hosts, getaddrinfo, deadline=None):
    content = SimpleNamespace(uri=[SimpleNamespace(ip=host) for host in hosts])
    with patch.object(discovery, "relayable_peer", return_value=True), \
            patch.object(discovery, "signer_of", return_value="ab" * 32), \
            patch.object(discovery, "content_of", return_value=content), \
            patch.object(socket, "getaddrinfo", getaddrinfo):
        return discovery.acceptable_claim(object(), "cd" * 32, deadline)


def test_a_peer_with_a_name_of_loopback_is_not_registered():
    assert not _claim_is_acceptable(["8.8.8.8", NAME], resolver("127.0.0.1"))
    assert _claim_is_acceptable(["8.8.8.8", NAME], resolver("1.1.1.1"))


def test_the_names_of_a_peer_have_one_deadline_together():
    release = threading.Event()

    def hangs(*args, **kwargs):
        release.wait(30)
        return []

    start = time.monotonic()
    try:
        assert not _claim_is_acceptable([f"n{i}.example.com" for i in range(50)], hangs,
                                        deadline=start + 0.3)
    finally:
        release.set()
    assert time.monotonic() - start < 5


# ----- the filter with no lookup ----------------------------------------------------------

def test_the_filter_of_the_boxes_asks_no_dns():
    # Anybody can write boxes with names. A lookup for each one would use the time of the run.
    lookup = resolver("127.0.0.1")
    with patch.object(socket, "getaddrinfo", lookup):
        assert peer_address.acceptable_address(NAME)
    assert lookup.asked == []
