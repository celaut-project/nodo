"""Callers and gateway agree on who has to present a Client, and say so when one is missing.

Every RPC the gateway gates (``client_gate.parse_with_client``) reads its payload at
index 1 and the Client at index 2, and the Client is the first message. These pin the places that disagreed with that:
an outbound Payable that never sent a Client, a refresh asking GetPeerInfo with no
client_id, and a StartService that answered a caller without one with an empty stream
instead of an error.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from protos import registry_pb2
    from src.manager import manager
    from src.utils.bee_client import BeeClient
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

START_SERVICE_IMPORT_ERROR = None
try:
    from bee_rpc import client as bee
    from protos.gateway_bee import StartService_input_indices
    from src.gateway import client_gate
    from src.gateway.client_gate import ClientRequired
    from src.gateway.iterables import abstract_input_service_iterable as base
    from src.gateway.iterables import start_service_iterable
except Exception as import_exc:  # pragma: no cover - environment-dependent
    START_SERVICE_IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OutboundCallsCarryAClientTests(unittest.TestCase):
    def test_payable_sends_the_client_at_index_two(self):
        payment = celaut_pb2.Payment(deposit_token="token")
        with mock.patch.object(BeeClient, "call_one") as call_one:
            BeeClient.payable(mock.MagicMock(), payment, client_id="c" * 32)
        kwargs = call_one.call_args.kwargs
        self.assertEqual(
            kwargs["indices_serializer"],
            {1: celaut_pb2.Payment, 2: celaut_pb2.Client},
        )
        self.assertEqual(
            kwargs["input"], [celaut_pb2.Client(client_id="c" * 32), payment]
        )

    def test_a_refresh_reuses_the_client_held_at_that_peer(self):
        with mock.patch.object(manager.sc, "get_peer_client", return_value="c" * 32), \
                mock.patch.object(manager, "_mint_client_over_channel") as mint, \
                mock.patch.object(BeeClient, "get_peer_info") as get_peer_info:
            manager.fetch_peer_info(mock.sentinel.channel, "peer")
        mint.assert_not_called()
        get_peer_info.assert_called_once_with(mock.sentinel.channel, client_id="c" * 32)

    def test_a_refresh_mints_and_stores_a_client_when_it_holds_none(self):
        with mock.patch.object(manager.sc, "get_peer_client", return_value=None), \
                mock.patch.object(manager, "_mint_client_over_channel",
                                  return_value="d" * 32), \
                mock.patch.object(manager.sc, "add_external_client") as store, \
                mock.patch.object(BeeClient, "get_peer_info") as get_peer_info:
            manager.fetch_peer_info(mock.sentinel.channel, "peer")
        store.assert_called_once_with(peer_id="peer", client_id="d" * 32)
        get_peer_info.assert_called_once_with(mock.sentinel.channel, client_id="d" * 32)


@unittest.skipIf(
    START_SERVICE_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {START_SERVICE_IMPORT_ERROR}",
)
class StartServiceChecksTheCallerOnceTests(unittest.TestCase):
    """The whole stream, start to final(): ``require_caller`` runs one time only."""

    def _run(self, require_caller):
        buffers = bee.serialize_to_buffer(
            message_iterator=[celaut_pb2.Client(client_id="c" * 32),
                              celaut_pb2.Hash(type=b"t", value=b"v")],
            indices=dict(StartService_input_indices))
        with mock.patch.object(client_gate, "require_caller", require_caller), \
                mock.patch.object(base, "find_service_hash", return_value=("a" * 64, True)):
            list(start_service_iterable.StartServiceIterable(buffers, mock.MagicMock()))

    def test_a_launch_that_fails_checks_the_caller_once(self):
        require = mock.MagicMock()
        with mock.patch.object(
            start_service_iterable.StartServiceIterable, "generate",
            side_effect=RuntimeError("launch failed"),
        ):
            with self.assertRaisesRegex(RuntimeError, "launch failed"):
                self._run(require)
        require.assert_called_once()

    def test_a_refused_caller_is_checked_once(self):
        require = mock.MagicMock(side_effect=ClientRequired("unknown client"))
        with self.assertRaises(ClientRequired):
            self._run(require)
        require.assert_called_once()


@unittest.skipIf(
    START_SERVICE_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {START_SERVICE_IMPORT_ERROR}",
)
class StartServiceStopsAnInstanceNobodyReceivedTests(unittest.TestCase):
    """#487: the call ended while the node launched. Nobody gets the instance."""

    SERVICE_HASH = "a" * 64

    def _generate(self, call_is_active):
        iterable = start_service_iterable.StartServiceIterable.__new__(
            start_service_iterable.StartServiceIterable
        )
        iterable.context = mock.MagicMock()
        iterable.context.is_active.return_value = call_is_active
        iterable.context.peer.return_value = "ipv4:192.168.200.10:40000"
        iterable.configuration = None
        iterable.client_id = "c" * 32
        iterable.recursion_guard_token = None
        iterable.recursion_guard_hops = None
        iterable.service_hash = self.SERVICE_HASH
        iterable.metadata = registry_pb2.Metadata()

        instance = celaut_pb2.ServiceInstance(token="instance-token")
        stop = mock.MagicMock()
        respond = mock.MagicMock(return_value=iter(["answer"]))
        module = start_service_iterable
        with mock.patch.object(module, "read_service_outline", return_value=celaut_pb2.Service()), \
                mock.patch.object(module, "get_service_hex_main_hash", return_value=self.SERVICE_HASH), \
                mock.patch.object(module, "launch_service", return_value=instance), \
                mock.patch.object(module, "stop_with_notice", stop), \
                mock.patch.object(module.BeeClient, "respond", respond):
            try:
                return list(iterable.generate()), stop, respond, None
            except Exception as e:
                return None, stop, respond, e

    def test_an_ended_call_stops_the_instance_and_sends_nothing(self):
        out, stop, respond, error = self._generate(call_is_active=False)

        stop.assert_called_once_with(token="instance-token", reason="call_abandoned")
        respond.assert_not_called()
        self.assertIsNone(out)
        self.assertIn("The instance is stopped", str(error))

    def test_an_active_call_gets_the_instance(self):
        out, stop, respond, error = self._generate(call_is_active=True)

        self.assertIsNone(error)
        stop.assert_not_called()
        self.assertEqual(out, ["answer"])
        self.assertEqual(
            respond.call_args.kwargs["message_iterator"].token, "instance-token"
        )


if __name__ == "__main__":
    unittest.main()
