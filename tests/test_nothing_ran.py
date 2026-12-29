"""The signal "this call started no instance" of a StartService error (#852).

The calls go through a real gRPC server with the real ``StartServiceIterable``. The launch
tests use ``launch_service`` with a real SQLite file; the virtualizer and the peers are
simulated.
"""
import unittest
from concurrent import futures
from unittest.mock import patch

import grpc

from tests import test_failed_start_stops as stops

from protos import celaut_pb2 as celaut, celaut_pb2_grpc  # noqa: E402
from src.gateway import nothing_ran, unknown_formal  # noqa: E402
from src.gateway.iterables import abstract_input_service_iterable as abstract  # noqa: E402
from src.gateway.iterables import start_service_iterable  # noqa: E402
from src.gateway.launcher import failed_start  # noqa: E402
from src.manager import orphan_starts  # noqa: E402
from src.utils.bee_client import BeeClient  # noqa: E402

base, launcher, delegation = stops.base, stops.launcher, stops.delegation
INITIAL = stops.INITIAL


class _Gateway(celaut_pb2_grpc.GatewayServicer):
    def StartService(self, request_iterator, context):
        yield from start_service_iterable.StartServiceIterable(request_iterator, context)


class _Answer(grpc.RpcError):
    """The error status that a peer answers."""

    def __init__(self, signal, code=grpc.StatusCode.UNKNOWN):
        super().__init__("the peer could not start it")
        self.signal, self._code = signal, code

    def code(self):
        return self._code

    def trailing_metadata(self):
        return ((nothing_ran.TRAILER, nothing_ran.VALUE),) if self.signal else ()


class TheStatusOfAStartService(unittest.TestCase):
    def setUp(self):
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
        celaut_pb2_grpc.add_GatewayServicer_to_server(_Gateway(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, None)
        self.channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.addCleanup(self.channel.close)
        for name, value in (
            ("find_service_hash", lambda _hash: (_hash.value.hex(), True)),
            ("block_receive", unittest.mock.MagicMock()),
            ("add_wanted", lambda *a, **k: None),
        ):
            patcher = patch.object(abstract, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("src.gateway.client_gate.require_caller",
                        lambda context, client_id: client_id)
        patcher.start()
        self.addCleanup(patcher.stop)

    def error(self, launch):
        """The error of a start whose ``launch_service`` is ``launch``."""
        with patch.object(start_service_iterable, "launch_service", side_effect=launch), \
                patch.object(start_service_iterable, "read_service_outline",
                             return_value=celaut.Service()), \
                patch.object(start_service_iterable, "read_metadata_from_disk",
                             return_value=object()), \
                patch.object(start_service_iterable, "get_service_hex_main_hash",
                             return_value="ab" * 32), \
                self.assertRaises(grpc.RpcError) as raised:
            BeeClient.start_service(
                self.channel,
                iter([celaut.Client(client_id="client-1"),
                      celaut.Hash(type=b"\x01", value=b"\xab" * 32)]),
                timeout=20)
        return raised.exception

    def test_a_refusal_with_no_charge_says_it(self):
        def launch(**_):
            raise RuntimeError("no candidate")

        self.assertTrue(nothing_ran.said(self.error(launch)))

    def test_a_charge_that_is_kept_does_not(self):
        def launch(outcome, **_):
            outcome.charged([lambda: True])
            raise RuntimeError("the guest did not start")

        self.assertFalse(nothing_ran.said(self.error(launch)))

    def test_a_charge_that_is_given_back_says_it(self):
        def launch(outcome, **_):
            container = []
            container.append(lambda: True)
            outcome.charged(container)
            container.pop()()
            raise RuntimeError("the build failed")

        self.assertTrue(nothing_ran.said(self.error(launch)))

    def test_a_refund_that_fails_does_not(self):
        def launch(outcome, **_):
            container = [lambda: False]
            outcome.charged(container)
            container.pop()()
            raise RuntimeError("the database is locked")

        self.assertFalse(nothing_ran.said(self.error(launch)))

    def test_a_failure_after_the_instance_exists_does_not(self):
        with patch.object(start_service_iterable.BeeClient, "respond",
                          side_effect=RuntimeError("cannot serialize")):
            error = self.error(lambda **_: celaut.ServiceInstance(token="vm-1"))
        self.assertFalse(nothing_ran.said(error))

    def test_a_refusal_for_a_formal_keeps_its_details(self):
        def launch(**_):
            raise start_service_iterable.NetworkPolicyRejection(
                "unknown formal", [celaut.Descriptor()])

        with patch.object(start_service_iterable.NetworkPolicyRejection, "__init__",
                          lambda self, rejection, unknown_formals: setattr(
                              self, "unknown_formals", unknown_formals)):
            error = self.error(launch)
        self.assertEqual(error.code(), grpc.StatusCode.FAILED_PRECONDITION)
        self.assertTrue(nothing_ran.said(error))
        self.assertIn(unknown_formal.DETAILS_KEY, dict(error.trailing_metadata()))


class AStartThatAPeerFails(stops._Delegated):
    def setUp(self):
        super().setUp()
        self.patch(delegation.statement_check, "peer_call_timeout", return_value=1.0)
        self.orphan = self.patch(delegation.orphan_starts, "stop_orphan", return_value=False)
        self.outcome = nothing_ran.StartOutcome()

    def fail(self, error):
        def start(*_, **__):
            raise error

        self.peer.start = start

    def two_peers(self):
        return self.candidates(self.peer.signer.peer_id, self.other.signer.peer_id)

    def attempts(self):
        return [dict(r) for r in self.sc._execute("SELECT * FROM start_attempts").fetchall()]

    def test_a_peer_that_says_that_nothing_ran_gets_no_charge(self):
        self.fail(_Answer(signal=True))
        with self.two_peers():
            self.launch(initial_mu=INITIAL, outcome=self.outcome)
        # One charge: that of the second candidate.
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)
        self.assertEqual(len(self.figures), 1)
        refused, = [a for a in self.attempts() if a["peer_id"] == self.peer.signer.peer_id]
        self.assertIsNotNone(refused["refused_at"])
        self.orphan.assert_not_called()

    def test_this_node_says_it_too_when_each_peer_said_it(self):
        self.fail(_Answer(signal=True))
        with self.candidates_of_one_peer(), self.assertRaisesRegex(Exception, "could not"):
            self.launch(initial_mu=INITIAL, outcome=self.outcome)
        self.assertEqual(self.funds(), base.FUNDS)
        self.assertTrue(self.outcome.nothing_ran())

    def test_an_error_with_no_signal_keeps_the_charge(self):
        self.fail(_Answer(signal=False))
        with self.two_peers(), self.assertRaises(failed_start.InstanceStillRuns):
            self.launch(initial_mu=INITIAL, outcome=self.outcome)
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)
        self.assertEqual(len(self.figures), 0)
        attempt, = self.attempts()
        # Not refused: the peer may keep its charge, and that is no fault.
        self.assertIsNone(attempt["refused_at"])
        self.assertFalse(self.outcome.nothing_ran())
        self.orphan.assert_called_once()


class ALocalStartThatKeepsTheCharge(stops._Failed):
    def test_this_node_does_not_say_that_nothing_ran(self):
        outcome = nothing_ran.StartOutcome()
        with self.fail_the_slots(), self.assertRaisesRegex(Exception, "no address"):
            self.launch(initial_mu=INITIAL, outcome=outcome)
        self.assertFalse(outcome.nothing_ran())


class AStartThatFailedThere(base._Node):
    def charged_attempt(self):
        self.sc.add_start_attempt("peer", "aa", 100)
        self.sc._execute("UPDATE start_attempts SET start_seq = 1")

    def test_it_is_not_asked_again(self):
        self.charged_attempt()
        self.assertEqual(self.sc.orphan_starts("peer"), ["aa"])
        with patch.object(orphan_starts, "ask_again", side_effect=_Answer(
                False, grpc.StatusCode.FAILED_PRECONDITION)):
            self.assertFalse(orphan_starts.stop_orphan("peer", "me", "aa", 1.0, self.sc))
        self.assertEqual(self.sc.orphan_starts("peer"), [])
        self.assertEqual(self.sc.peers_with_unsettled_starts(0), [])

    def test_a_start_that_still_runs_is_asked_again(self):
        self.charged_attempt()
        with patch.object(orphan_starts, "ask_again", side_effect=_Answer(
                False, grpc.StatusCode.ABORTED)):
            orphan_starts.stop_orphan("peer", "me", "aa", 1.0, self.sc)
        self.assertEqual(self.sc.orphan_starts("peer"), ["aa"])


if __name__ == "__main__":
    unittest.main()
