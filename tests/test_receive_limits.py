"""The limits of what one receive from a remote writes to disk (``receive_limits``).

Each path that gets a message of a peer or of a client in Dir mode refuses a larger one and
leaves no file in the cache, in the block directory or in the registry.
"""
import os
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from bee_rpc import client as bee
    from bee_rpc.utils import Enviroment, MessageTooLarge, modify_env

    from protos import celaut_pb2 as celaut, succession_pb2
    from protos import succession_bee
    from protos.gateway_bee import rpc_input, rpc_output
    from src.gateway import client_gate
    from src.gateway.iterables import abstract_input_service_iterable as aisi
    from src.gateway.iterables import start_service_iterable
    from src.gateway.iterables.estimated_cost_iterable import GetServiceEstimatedCostIterable
    from src.gateway.iterables.start_service_iterable import StartServiceIterable
    from src.gateway.iterables.succession_iterables import PushSuccessionIterable
    from src.manager import maintain
    from src.utils import bee_client, receive_limits
    from src.utils.bee_client import BeeClient
    from src.utils.config import ConfigManager
    from src.utils.config_validation import ConfigValidationError, validate_service_receive_config
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

LIMIT = 4096
BIG = 4 * LIMIT


def _stream(messages, indices) -> list:
    return list(bee.serialize_to_buffer(message_iterator=messages, indices=dict(indices)))


def _stub(buffers):
    """A stub of which each RPC answers ``buffers``."""
    class Stub:
        def __init__(self, channel):
            pass

        def __getattr__(self, name):
            return lambda request_iterator, timeout=None: iter(buffers)

    return Stub


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReceiveLimitTests(unittest.TestCase):
    def setUp(self):
        saved = (Enviroment.cache_dir, Enviroment.block_dir)
        self.root = tempfile.mkdtemp(prefix="receive-limits-")
        self.addCleanup(shutil.rmtree, self.root, True)
        # Cleanups run last to first: the folders go back before they are removed.
        self.addCleanup(lambda: (setattr(Enviroment, "cache_dir", saved[0]),
                                 setattr(Enviroment, "block_dir", saved[1])))
        self.cache, self.blocks, self.registry, self.metadata = (
            os.path.join(self.root, name) + os.sep
            for name in ("cache", "blocks", "registry", "metadata"))
        for path in (self.cache, self.blocks, self.registry, self.metadata):
            os.makedirs(path)
        modify_env(cache_dir=self.cache, block_dir=self.blocks)
        for target, name, value in (
                (aisi, "REGISTRY", self.registry),
                (aisi, "METADATA_REGISTRY", self.metadata),
                (start_service_iterable, "REGISTRY", self.registry),
                (maintain, "REGISTRY", self.registry),
                (maintain, "METADATA_REGISTRY", self.metadata),
                (receive_limits, "PEER_MESSAGE_BYTES", LIMIT),
                (receive_limits, "service_bytes", lambda: LIMIT),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def assert_nothing_left(self):
        # bee-rpc keeps its empty folder in the cache.
        for path in (self.cache, self.blocks, self.registry, self.metadata):
            self.assertEqual([name for _, _, names in os.walk(path) for name in names], [], path)

    # -- the information of a peer and the successions ----------------------------------

    def _peer_call(self, call, stub_module, stub_name, indices, message):
        buffers = _stream(message, indices)
        with patch.object(stub_module, stub_name, _stub(buffers)):
            return call(None)

    def test_get_peer_info(self):
        with self.assertRaises(MessageTooLarge):
            self._peer_call(BeeClient.get_peer_info, bee_client.celaut_pb2_grpc, "GatewayStub",
                            rpc_output("GetPeerInfo"),
                            celaut.Signed(signature=b"s", body=b"x" * BIG))
        self.assert_nothing_left()

    def test_list_peers(self):
        with self.assertRaises(MessageTooLarge):
            self._peer_call(lambda c: list(BeeClient.list_peers(c)),
                            bee_client.celaut_pb2_grpc, "GatewayStub",
                            rpc_output("ListPeers"),
                            celaut.Signed(signature=b"s", body=b"x" * BIG))
        self.assert_nothing_left()

    def test_get_successions(self):
        with self.assertRaises(MessageTooLarge):
            self._peer_call(lambda c: list(BeeClient.get_successions(c)),
                            bee_client.succession_pb2_grpc, "SuccessionsStub",
                            succession_bee.rpc_output("Get"),
                            succession_pb2.Succession(by_old=celaut.Signed(body=b"x" * BIG)))
        self.assert_nothing_left()

    def test_a_peer_message_within_the_limit_passes(self):
        sent = celaut.Signed(signature=b"s", body=b"x" * (LIMIT // 2))
        got = self._peer_call(BeeClient.get_peer_info, bee_client.celaut_pb2_grpc, "GatewayStub",
                              rpc_output("GetPeerInfo"), sent)
        self.assertEqual(got.signature, b"s")

    def test_push_succession(self):
        request = _stream([celaut.Client(client_id="c"),
                           succession_pb2.Succession(by_old=celaut.Signed(body=b"x" * BIG))],
                          succession_bee.rpc_input("Push"))
        with patch.object(client_gate, "require_caller", return_value="c"), \
                self.assertRaises(MessageTooLarge):
            list(PushSuccessionIterable(iter(request), Mock()))
        self.assert_nothing_left()

    # -- a service -----------------------------------------------------------------------

    @staticmethod
    def _big_service():
        return celaut.Service(container=celaut.Service.Container(filesystem=b"x" * BIG))

    def _request_with_a_service(self, iterable):
        request = _stream([celaut.Client(client_id="c"),
                           celaut.Hash(type=aisi.CONFIGURED_HASH_ID, value=b"\1" * 32),
                           self._big_service()], rpc_input("StartService"))
        with patch.object(client_gate, "require_caller", return_value="c"), \
                patch.object(aisi, "add_wanted"), \
                patch.object(aisi.AbstractInputServiceIterable, "_caller_may_want_sources",
                             lambda _: False), \
                self.assertRaises(MessageTooLarge):
            context = Mock()
            context.trailing_metadata.return_value = ()
            list(iterable(iter(request), context))
        self.assert_nothing_left()

    def test_start_service(self):
        self._request_with_a_service(StartServiceIterable)

    def test_get_service_estimated_cost(self):
        self._request_with_a_service(GetServiceEstimatedCostIterable)

    def _get_service_from_a_peer(self, messages) -> list:
        """``fetch_service_from_peers`` with a peer that answers ``messages``. The log."""
        buffers = _stream(messages, rpc_output("GetService"))
        logged = []
        with patch.object(bee_client.celaut_pb2_grpc, "GatewayStub", _stub(buffers)), \
                patch.object(maintain, "peers_id_iterator", lambda: iter(["peer"])), \
                patch.object(maintain, "get_client_id_on_other_peer", lambda peer_id: "me"), \
                patch.object(maintain, "_get_service_channel", lambda peer: (None, None)), \
                patch.object(maintain, "_get_service_backoff", {}), \
                patch.object(maintain.log, "LOGGER", logged.append), \
                patch.object(maintain.partial_service, "omit_fs_enabled", lambda: False):
            self.assertFalse(maintain.fetch_service_from_peers("01" * 32))
        return logged

    def test_get_service_of_a_peer(self):
        logged = self._get_service_from_a_peer(self._big_service())
        self.assertTrue([line for line in logged if f"more than {LIMIT} bytes" in line], logged)
        self.assert_nothing_left()

    def test_get_service_of_a_peer_that_answers_two_services(self):
        service = celaut.Service(container=celaut.Service.Container(filesystem=b"x" * 100))
        logged = self._get_service_from_a_peer([service, service])
        self.assertTrue([line for line in logged if "more than one service" in line], logged)
        self.assert_nothing_left()

    def _request_with_two_services(self, iterable):
        """Each service of a request is removed when the node does not keep it."""
        service = celaut.Service(container=celaut.Service.Container(filesystem=b"x" * 100))
        request = _stream([celaut.Client(client_id="c"),
                           celaut.Hash(type=aisi.CONFIGURED_HASH_ID, value=b"\1" * 32),
                           service, service], rpc_input("StartService"))
        with patch.object(client_gate, "require_caller", return_value="c"), \
                patch.object(aisi, "add_wanted"), \
                patch.object(aisi.AbstractInputServiceIterable, "_caller_may_want_sources",
                             lambda _: False), \
                patch.object(aisi.service_canonical, "verify_received_id"), \
                patch.object(aisi.service_canonical, "enforce_spec_path"), \
                patch.object(aisi.service_canonical, "enforce_bibliography_path"), \
                patch.object(aisi, "save_service", return_value=False) as save, \
                self.assertRaises(Exception):
            context = Mock()
            context.trailing_metadata.return_value = ()
            list(iterable(iter(request), context))
        self.assertEqual(save.call_count, 2)
        self.assert_nothing_left()

    def test_start_service_with_two_services(self):
        self._request_with_two_services(StartServiceIterable)

    def test_estimated_cost_with_two_services(self):
        self._request_with_two_services(GetServiceEstimatedCostIterable)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ServiceLimitSettingTests(unittest.TestCase):
    def setUp(self):
        load_example_config()

    def test_the_default_and_the_value_of_the_operator(self):
        self.assertEqual(receive_limits.PEER_MESSAGE_BYTES, 256 * 1024 ** 2)
        self.assertEqual(receive_limits.service_bytes(), 16 * 1024 ** 3)
        for raw, limit in (("", 16 * 1024 ** 3), (None, 16 * 1024 ** 3), (1000, 1000),
                           ("2000", 2000)):
            with patch.object(ConfigManager(), "get", lambda *args, **kwargs: raw):
                self.assertEqual(receive_limits.service_bytes(), limit)

    def test_a_value_that_is_not_a_number_of_bytes_is_refused(self):
        for raw in (0, -1, "16GiB", True, 1.5):
            with self.assertRaises(ConfigValidationError, msg=repr(raw)):
                validate_service_receive_config({"main": {"MAX_SERVICE_RECEIVE_SIZE": raw}})
        validate_service_receive_config({"main": {"MAX_SERVICE_RECEIVE_SIZE": ""}})


if __name__ == "__main__":
    unittest.main()
