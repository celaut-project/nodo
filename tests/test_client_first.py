"""The ``Client`` is the first message of each request that identifies its caller with it.

The node checks the ``Client`` before it reads the rest of the request. A caller that is not
identified makes the node keep at most ``receive_limits.SMALL_MESSAGE_BYTES`` in memory, and
nothing on disk.
"""
import shutil
import tempfile
import os
import unittest
import uuid
from unittest.mock import Mock, patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from bee_rpc.utils import Enviroment, modify_env
    from bee_rpc import buffer_pb2
    from bee_rpc import client as bee
    from mnemonic import Mnemonic
    from protos import celaut_pb2 as celaut
    from protos import succession_pb2
    from protos.gateway_bee import (
        GATEWAY_RPCS, StartService_input_indices, rpc_input, rpc_output)
    from protos.succession_bee import SUCCESSION_RPCS
    from src.gateway import client_gate
    from src.gateway.extension_services import SuccessionsService
    from src.gateway.gateway import Gateway
    from src.utils import bee_client, receive_limits
    from src.utils.bee_client import BeeClient
    from src.identity import node_identity, signed
    from src.tunneling.rpc_tunnel import TunnelError, request_messages, tunnel_request
    from src.utils import descriptor_blocks
    import src.gateway.iterables.abstract_input_service_iterable as aisi
    from src.gateway.iterables.estimated_cost_iterable import GetServiceEstimatedCostIterable
    from src.gateway.iterables.start_service_iterable import StartServiceIterable
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


RPCS = {} if IMPORT_ERROR else {**GATEWAY_RPCS, **SUCCESSION_RPCS}
CALLER = "client-that-the-node-knows"


def _own_cache_dir(case):
    """bee-rpc writes some of the test messages to its cache: give the test its own."""
    saved = Enviroment.cache_dir
    root = tempfile.mkdtemp(prefix="client-first-")
    case.addCleanup(shutil.rmtree, root, True)
    case.addCleanup(lambda: setattr(Enviroment, "cache_dir", saved))
    modify_env(cache_dir=root + os.sep)


def _client_index(rpc):
    return next(i for i, t in RPCS[rpc].input.items() if t is celaut.Client)


def _handler(rpc):
    if rpc in SUCCESSION_RPCS:
        return getattr(SuccessionsService(), rpc)
    return getattr(Gateway(), rpc)


def _endless(index, taken):
    """One message at ``index`` that is far over the small limit and never ends."""
    chunk = b"x" * (32 * 1024)
    yield buffer_pb2.Buffer(head=buffer_pb2.Buffer.Head(index=index), chunk=chunk)
    while len(taken) < 1000:
        taken.append(None)
        yield buffer_pb2.Buffer(chunk=chunk)


def _buffers(messages, rpc):
    return bee.serialize_to_buffer(message_iterator=messages, indices=rpc_input(rpc)
                                   if rpc in GATEWAY_RPCS else dict(RPCS[rpc].input))


class _Context:
    def peer(self):
        return "ipv4:9.9.9.9:4442"

    def is_active(self):
        return True

    def abort(self, code, details):
        raise AssertionError(f"{code}: {details}")

    def trailing_metadata(self):
        return ()

    def set_trailing_metadata(self, metadata):
        pass


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class NothingIsSavedForAnUnidentifiedCallerTests(unittest.TestCase):

    def setUp(self):
        _own_cache_dir(self)

    def _refused(self, iterable_class, messages):
        service = celaut.Service(bibliography=[celaut.Descriptor(
            parts=[celaut.Descriptor.Part(text=b"a service" * 100000)])])
        hash_message = celaut.Hash(type=b"t", value=b"v")
        buffers = iter(list(bee.serialize_to_buffer(
            message_iterator=messages + [hash_message, service],
            indices=dict(StartService_input_indices))))
        with patch.object(client_gate, "get_internal_service_id_by_uri", return_value=""), \
                patch.object(aisi, "find_service_hash", return_value=("a" * 64, False)), \
                patch.object(aisi.service_canonical, "verify_received_id"), \
                patch.object(aisi.service_canonical, "enforce_spec_path"), \
                patch.object(aisi.service_canonical, "enforce_bibliography_path"), \
                patch.object(aisi, "save_service", return_value=True) as save, \
                patch.object(aisi, "add_wanted") as wanted, \
                patch.object(bee, "generate_random_dir", wraps=bee.generate_random_dir) as made:
            with self.assertRaises(client_gate.ClientRequired):
                list(iterable_class(buffers, _Context()))
        save.assert_not_called()
        made.assert_not_called()
        wanted.assert_not_called()

    def test_start_service_with_no_client(self):
        self._refused(StartServiceIterable, [])

    def test_estimated_cost_with_no_client(self):
        self._refused(GetServiceEstimatedCostIterable, [])

    def test_start_service_with_a_client_that_the_node_did_not_make(self):
        self._refused(StartServiceIterable, [celaut.Client(client_id="not-made-here")])


class _Gate(unittest.TestCase):
    """The node knows the client ``CALLER`` only, and no local instance."""

    def setUp(self):
        _own_cache_dir(self)
        for target, name, value in (
                (client_gate, "get_internal_service_id_by_uri", lambda uri: ""),
                (client_gate, "verify_client_id", lambda client_id: client_id == CALLER),
                (client_gate.sc, "client_exists", lambda client_id: client_id == CALLER),
                (client_gate, "_window", client_gate._ClientCallWindow())):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


def _rpcs(*auth):
    return sorted(rpc for rpc, shape in RPCS.items() if shape.auth in auth)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class EachRpcTests(_Gate):

    def test_a_client_rpc_refuses_a_request_that_does_not_start_with_a_client(self):
        for rpc in _rpcs("client"):
            with self.subTest(rpc=rpc):
                others = [i for i in RPCS[rpc].input if i != _client_index(rpc)]
                # A method with the Client only: index 0, which bee-rpc reads as raw bytes.
                taken = []
                stream = _endless(others[0] if others else 0, taken)
                with self.assertRaisesRegex(client_gate.ClientRequired, "first message"):
                    list(_handler(rpc)(stream, _Context()))
                self.assertEqual(taken, [])

    def test_a_client_rpc_refuses_a_client_that_the_node_does_not_know(self):
        for rpc in _rpcs("client"):
            with self.subTest(rpc=rpc):
                taken = []

                def stream():
                    yield from _buffers([celaut.Client(client_id="another")], rpc)
                    taken.append(None)
                    yield buffer_pb2.Buffer(chunk=b"x")

                with self.assertRaises(client_gate.ClientRequired):
                    list(_handler(rpc)(stream(), _Context()))
                self.assertEqual(taken, [])

    def test_the_client_has_the_small_limit(self):
        for rpc in _rpcs("client", "token+client"):
            with self.subTest(rpc=rpc):
                taken = []
                with self.assertRaisesRegex(Exception, "more than 65536 bytes"):
                    list(_handler(rpc)(_endless(_client_index(rpc), taken), _Context()))
                self.assertLess(len(taken), 5)

    def test_a_token_rpc_keeps_the_small_limit_for_a_caller_with_no_client(self):
        for rpc in _rpcs("token+client"):
            with self.subTest(rpc=rpc):
                taken = []
                with self.assertRaisesRegex(Exception, "more than 65536 bytes"):
                    list(_handler(rpc)(_endless(1, taken), _Context()))
                self.assertLess(len(taken), 5)

    def test_a_block_in_the_client_is_refused(self):
        block = buffer_pb2.Buffer.Block(
            hashes=[buffer_pb2.Buffer.Block.Hash(type=b"t", value=b"v")])
        stream = [buffer_pb2.Buffer(head=buffer_pb2.Buffer.Head(index=1), chunk=b""),
                  buffer_pb2.Buffer(block=block)]
        with self.assertRaisesRegex(client_gate.ClientRequired, "no blocks"):
            client_gate.read_caller(iter(stream), _Context(), "GetPeerInfo")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ParseTests(_Gate):

    def test_an_identified_caller_can_send_a_large_payload(self):
        sent = celaut.Signed(body=b"x" * (2 * receive_limits.SMALL_MESSAGE_BYTES))
        payload, caller = client_gate.parse_with_client(
            _buffers([celaut.Client(client_id=CALLER), sent], "IntroducePeer"),
            _Context(), method="IntroducePeer")
        self.assertEqual((payload, caller.id, caller.client_id), (sent, CALLER, CALLER))

    def test_an_unidentified_caller_of_a_token_rpc_gets_its_small_payload_read(self):
        sent = celaut.TokenMessage(token="t" * 64)
        payload, caller = client_gate.parse_with_client(
            _buffers([sent], "StopService"), _Context(), method="StopService")
        self.assertEqual((payload, caller.id), (sent, ""))
        self.assertIsInstance(caller.refusal, client_gate.ClientRequired)

    def test_a_client_after_the_first_message_is_refused(self):
        messages = [celaut.Signed(body=b"b"), celaut.Client(client_id=CALLER)]
        with self.assertRaises(client_gate.ClientRequired):
            client_gate.parse_with_client(
                _buffers(messages, "IntroducePeer"), _Context(), method="IntroducePeer")
        messages = [celaut.Client(client_id=CALLER), celaut.Client(client_id=CALLER)]
        with self.assertRaises(client_gate.ClientRequired):
            client_gate.parse_with_client(
                _buffers(messages, "IntroducePeer"), _Context(), method="IntroducePeer")

    def test_a_local_instance_needs_no_client(self):
        sent = celaut.Signed(body=b"x" * (2 * receive_limits.SMALL_MESSAGE_BYTES))
        with patch.object(client_gate, "get_internal_service_id_by_uri",
                          lambda uri: "instance"):
            payload, caller = client_gate.parse_with_client(
                _buffers([sent], "IntroducePeer"), _Context(), method="IntroducePeer")
        self.assertEqual((payload, caller.id, caller.client_id), (sent, "instance", ""))

    def test_each_call_counts_one_time(self):
        for rpc, payload in (("IntroducePeer", celaut.Signed(body=b"b")),
                             ("StopService", celaut.TokenMessage(token="t"))):
            with self.subTest(rpc=rpc), \
                    patch.object(client_gate._window, "allow", return_value=True) as allow, \
                    patch.object(client_gate.sc, "father_of", return_value=CALLER):
                _, caller = client_gate.parse_with_client(
                    _buffers([celaut.Client(client_id=CALLER), payload], rpc),
                    _Context(), method=rpc)
                if RPCS[rpc].auth == "token+client":
                    client_gate.require_father(caller, "t")
                allow.assert_called_once_with(CALLER)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SenderTests(unittest.TestCase):
    """Each call that the node makes sends the Client first."""

    CALLS = {
        "StopService": lambda: BeeClient.stop_service(None, "t", client_id="c"),
        "ModifyDeposit": lambda: BeeClient.modify_deposit(
            None, celaut.Amount(n="1"), "t", client_id="c"),
        "GetPeerInfo": lambda: BeeClient.get_peer_info(None, client_id="c"),
        "ListPeers": lambda: list(BeeClient.list_peers(None, client_id="c")),
        "GetReputationProofs": lambda: list(BeeClient.get_reputation_proofs(None, client_id="c")),
        "PushReputationProof": lambda: BeeClient.push_reputation_proof(
            None, celaut.Signed(body=b"b"), client_id="c"),
        "GetObject": lambda: BeeClient.get_object(None, celaut.Hash(value=b"h"), client_id="c"),
        "ResolveNetwork": lambda: BeeClient.resolve_network(
            None, celaut.Service.Network(), client_id="c"),
        "LocateShare": lambda: BeeClient.locate_share(
            None, Mock(to_request=lambda: celaut.ShareLocationRequest(name="n")), "c"),
        "IntroducePeer": lambda: BeeClient.introduce_peer(
            None, celaut.Signed(body=b"b"), client_id="c"),
        "AssociateClient": lambda: BeeClient.associate_client(None, "c", celaut.Signed(body=b"b")),
        "GenerateDepositToken": lambda: BeeClient.generate_deposit_token(None, "c"),
        "Payable": lambda: BeeClient.payable(None, celaut.Payment(deposit_token="t"), "c"),
        "GetResourceAvailability": lambda: BeeClient.get_resource_availability(
            None, celaut.Service.Container(), client_id="c"),
        "GetService": lambda: list(BeeClient.get_service(
            None, celaut.Hash(value=b"h"), client_id="c")),
        "GetClientMetrics": lambda: BeeClient.get_client_metrics(None, "c"),
        "GetBalanceStatement": lambda: BeeClient.get_balance_statement(None, "c"),
        "Get": lambda: list(BeeClient.get_successions(None, client_id="c")),
        "Push": lambda: BeeClient.push_succession(
            None, succession_pb2.Succession(by_old=celaut.Signed(body=b"b")), client_id="c"),
    }

    # These two send what service_extended gives, and it starts with the Client.
    BY_SERVICE_EXTENDED = ("StartService", "GetServiceEstimatedCost")
    # No method of BeeClient: a service calls it.
    NOT_SENT = ("ModifyServiceSystemResources",)

    def setUp(self):
        _own_cache_dir(self)

    def _first_index(self, rpc):
        sent = []

        class Stub:
            def __init__(self, channel):
                pass

            def __getattr__(self, name):
                def call(request_iterator, timeout=None):
                    sent.append(next(iter(request_iterator)))
                    raise ConnectionError("sent")
                return call

        with patch.object(bee_client.celaut_pb2_grpc, "GatewayStub", Stub), \
                patch.object(bee_client.succession_pb2_grpc, "SuccessionsStub", Stub):
            with self.assertRaisesRegex(ConnectionError, "sent"):
                self.CALLS[rpc]()
        return sent[0].head.index

    def test_the_client_goes_first(self):
        self.assertEqual(
            set(self.CALLS) | set(self.BY_SERVICE_EXTENDED) | set(self.NOT_SENT),
            set(_rpcs("client", "token+client")))
        for rpc in sorted(self.CALLS):
            with self.subTest(rpc=rpc):
                self.assertEqual(self._first_index(rpc), _client_index(rpc))

    def test_service_extended_starts_with_the_client(self):
        from src.utils.utils import service_extended
        metadata = Mock()
        metadata.hashtag.hash = [celaut.Hash(type=b"t", value=b"v")]
        first = next(service_extended(metadata=metadata, client_id="c", send_only_hashes=True))
        self.assertEqual(first, celaut.Client(client_id="c"))


def _wire(messages, rpc="ServiceTunnel"):
    """The buffers that the node sends for ``messages``, with their blocks."""
    return bee.serialize_to_buffer(
        message_iterator=descriptor_blocks.wire(iter(messages)), indices=dict(rpc_input(rpc)))


def _request(**settings):
    return tunnel_request("t" * 64, 8080, **settings)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ServiceTunnelTests(unittest.TestCase):

    def setUp(self):
        _own_cache_dir(self)

    def test_the_real_request_with_each_setting_fits_and_the_payload_follows(self):
        for request in (_request(), _request(instance_ref="ab" * 32, receipts=True, remaining_hops=8)):
            messages = request_messages(_wire([request, b"payload", b"more"]))
            self.assertEqual(list(messages), [request, b"payload", b"more"])
            print(f"TunnelRequest: {request.ByteSize()} bytes")
            self.assertLess(request.ByteSize(), receive_limits.TUNNEL_HANDSHAKE_BYTES)

    def test_nothing_is_read_after_the_first_message_until_the_node_asks(self):
        taken = []

        def stream():
            yield from _wire([_request()])
            taken.append(None)
            yield from _wire([b"payload"])

        messages = request_messages(stream())
        next(messages)
        self.assertEqual(taken, [])

    def test_a_first_message_over_the_limit_is_refused(self):
        with patch.object(receive_limits, "TUNNEL_HANDSHAKE_BYTES", 1024):
            taken = []
            with self.assertRaisesRegex(TunnelError, "more than 1024 bytes"):
                next(request_messages(_endless(1, taken)))
        self.assertLess(len(taken), 5)

    def test_the_payload_has_the_normal_limit(self):
        big = b"x" * (receive_limits.TUNNEL_HANDSHAKE_BYTES + 1)
        messages = request_messages(_wire([_request(), big]))
        self.assertEqual(list(messages)[1], big)

    def test_a_first_message_that_is_payload_is_refused_at_once(self):
        taken = []
        with self.assertRaises(TunnelError):
            next(request_messages(_endless(0, taken)))
        self.assertEqual(taken, [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class GenerateClientTests(unittest.TestCase):
    """The node checks the Client, then it makes the client, and only then reads the binding."""

    def setUp(self):
        _own_cache_dir(self)

    def _call(self, buffers, answer=None, difficulty=0):
        from src.manager import manager
        from src.gateway import gateway as gateway_module
        self.bound = []
        with patch.object(manager, "current_difficulty", return_value=difficulty), \
                patch.object(manager.sc, "client_exists", return_value=False), \
                patch.object(manager.sc, "count_clients_created", return_value=0), \
                patch.object(manager.sc, "add_client") as add, \
                patch.object(manager, "server_secret", return_value=b"s" * 32), \
                patch.object(manager, "associate_client_with_peer",
                             side_effect=lambda cid, binding, **kw: (
                                 self.bound.append(binding), (False, "no"))[1]):
            out = list(BeeClient.parse(
                iter(list(gateway_module.Gateway().GenerateClient(buffers, _Context()))),
                indices=rpc_output("GenerateClient")))
        self.added = add.call_count
        return out

    def _first(self):
        return celaut.Client(client_seed=uuid.uuid4().hex)

    def test_the_binding_is_read_after_the_client_is_made(self):
        binding = celaut.Signed(body=b"b" * (2 * receive_limits.SMALL_MESSAGE_BYTES))
        out = self._call(_wire([self._first(), binding], "GenerateClient"))
        self.assertEqual((self.added, self.bound), (1, [binding]))
        self.assertIsInstance(out[0], celaut.Client)

    def test_an_empty_binding_does_not_make_the_node_wait(self):
        def stream():
            yield from _wire([self._first(), celaut.Signed()], "GenerateClient")
            raise AssertionError("The node read after the second message.")

        self._call(stream())
        self.assertEqual((self.added, self.bound), (1, []))

    def test_no_binding_and_a_bad_binding_make_the_client_too(self):
        self._call(_wire([self._first()], "GenerateClient"))
        self.assertEqual((self.added, self.bound), (1, []))

        def too_large():
            yield from _wire([self._first()], "GenerateClient")
            yield from _endless(2, [])

        with patch.object(receive_limits, "BINDING_MESSAGE_BYTES", 1024):
            self._call(too_large())
        self.assertEqual((self.added, self.bound), (1, []))

    def test_the_binding_is_not_read_when_a_proof_of_work_is_required(self):
        parsed = []
        original = BeeClient.read_first_message

        def read(*args, **kwargs):
            parsed.append(kwargs["accepted"])
            return original(*args, **kwargs)

        with patch.object(BeeClient, "read_first_message", read):
            out = self._call(
                _wire([self._first(), celaut.Signed(body=b"b")], "GenerateClient"), difficulty=8)
        self.assertIsInstance(out[0], celaut.PoWRequired)
        self.assertEqual((self.added, self.bound, parsed), (0, [], [{1}]))

    def test_a_binding_in_first_place_is_refused_with_nothing_more_read(self):
        taken = []
        with self.assertRaisesRegex(Exception, "client_seed"):
            self._call(_endless(2, taken))
        self.assertEqual(taken, [])

    def test_the_binding_that_the_node_sends_fits(self):
        with patch.object(node_identity, "get_identity_mnemonic",
                          return_value=Mnemonic("english").generate()):
            size = signed.wrap(self._first()).ByteSize()
        print(f"binding Signed: {size} bytes")
        self.assertLess(size, receive_limits.BINDING_MESSAGE_BYTES)

    def test_the_sender_sends_the_client_and_then_the_binding_or_an_empty_one(self):
        for binding in (None, celaut.Signed(body=b"b")):
            with self.subTest(binding=binding):
                with patch.object(BeeClient, "call_one") as call, \
                        patch.object(bee_client.celaut_pb2_grpc, "GatewayStub"):
                    BeeClient.generate_client(None, "seed", binding=binding)
                self.assertEqual(
                    call.call_args.kwargs["input"],
                    [celaut.Client(client_seed="seed"), binding or celaut.Signed()])


if __name__ == "__main__":
    unittest.main()
