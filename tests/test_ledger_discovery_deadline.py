"""Peer discovery keeps its deadline (issue #786): a locator that does not answer and boxes
that are not locators cannot take more than the time of the run.

The explorer and the ERG of a proof are replaced. The silent node is a real gRPC server on
the loopback address, which takes each call and never answers."""
import itertools
import socket
import threading
import time
from concurrent import futures
from unittest.mock import MagicMock, patch

import grpc
import pytest

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2, celaut_pb2_grpc
from src.reputation_system.contracts.ergo import peers as ergo_peers
from tests.test_ledger_locator_reader import ERG, box

#: The time that the run of a test has, and the time that the test waits for its end.
RUN_SECONDS = 2
WAIT_SECONDS = 15


@pytest.fixture
def silent_node():
    release = threading.Event()

    def silent(request_iterator, context):
        release.wait(WAIT_SECONDS * 2)
        yield from ()

    class Silent(celaut_pb2_grpc.GatewayServicer):
        GenerateClient = staticmethod(silent)
        GetPeerInfo = staticmethod(silent)

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    celaut_pb2_grpc.add_GatewayServicer_to_server(Silent(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    yield lambda target, timeout=None: (grpc.insecure_channel(f"127.0.0.1:{port}"), "ab" * 32)
    release.set()
    server.stop(None)


def run(found, seconds=RUN_SECONDS):
    """``well_reputed_peers`` on a thread, so a run that does not end fails the test."""
    ended = []
    patches = [
        patch.object(ergo_peers, "_opinion_boxes", return_value=found),
        patch.object(ergo_peers, "explorer_api_url", return_value="http://explorer"),
        patch.object(ergo_peers, "proof_standing",
                     return_value=MagicMock(contract_nanoerg=ERG)),
    ]
    for p in patches:
        p.start()
    try:
        thread = threading.Thread(
            target=lambda: ended.append(
                ergo_peers.well_reputed_peers(1, time.monotonic() + seconds)),
            daemon=True)
        thread.start()
        thread.join(WAIT_SECONDS)
    finally:
        for p in patches:
            p.stop()
    assert ended, "the run did not end"
    return ended[0]


def test_a_node_that_does_not_answer_generate_client_stops_at_the_deadline(silent_node):
    with patch("src.identity.grpc_transport.channel_and_peer_id", side_effect=silent_node):
        assert run(iter([box(1)])) == []


def test_a_node_that_does_not_answer_get_peer_info_stops_at_the_deadline(silent_node):
    with patch("src.identity.grpc_transport.channel_and_peer_id", side_effect=silent_node), \
            patch("src.manager.manager.mint_client_id_on_channel", return_value="client"):
        assert run(iter([box(1)])) == []


def test_a_proof_of_work_that_is_too_large_stops_at_the_deadline():
    now = int(time.time())
    required = celaut_pb2.PoWRequired(
        challenge="c", difficulty=64, issued_at=now, expires_at=now + 10 ** 6)
    with patch("src.identity.grpc_transport.channel_and_peer_id",
               return_value=(MagicMock(), "ab" * 32)), \
            patch("src.utils.bee_client.BeeClient.generate_client", return_value=required):
        assert run(iter([box(1)])) == []


def test_boxes_that_are_not_locators_leave_time_to_try_a_locator():
    def pages():
        yield box(1)
        for _ in itertools.count():
            time.sleep(0.02)
            yield {"boxId": "junk"}

    with patch.object(ergo_peers, "RPC_TIMEOUT_SECONDS", 1, create=True), \
            patch.object(ergo_peers, "fetch_peer", return_value=None) as fetch:
        run(pages())
    assert fetch.called


def test_a_tcp_listener_that_does_not_speak_tls_stops_at_the_deadline():
    # The kernel accepts the connection, and the listener sends no byte. The certificate
    # fetch has its own timeout (5 s on the clearnet), longer than the run.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        target = f"127.0.0.1:{listener.getsockname()[1]}"
        with patch.object(ergo_peers.locators, "target", return_value=target):
            started = time.monotonic()
            assert run(iter([box(1)])) == []
            assert time.monotonic() - started < RUN_SECONDS + 1.5


def test_a_short_run_reads_more_than_one_locator():
    def pages():
        yield box(1)
        time.sleep(0.2)
        yield box(2, ip="1.1.1.1", proof="b2" * 32)

    with patch.object(ergo_peers, "fetch_peer", return_value=None) as fetch:
        run(pages(), seconds=4)
    assert fetch.call_count == 2
