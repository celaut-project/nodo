"""The limit in memory of each direction of each RPC (``receive_limits``).

A direction whose types cannot carry a document has a small limit. A larger message is
refused while it arrives: the node does not read the rest of the stream.
"""
import itertools
import unittest
from unittest.mock import Mock, patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from bee_rpc import buffer_pb2
    from bee_rpc import client as bee
    from bee_rpc.control import READ_AHEAD_BYTES
    from bee_rpc.utils import CHUNK_SIZE, MessageTooLarge
    from google.protobuf.descriptor import FieldDescriptor

    from protos import celaut_pb2 as celaut
    from protos.gateway_bee import GATEWAY_RPCS, rpc_input, rpc_output
    from protos.succession_bee import SUCCESSION_RPCS
    from src.gateway import client_gate
    from src.gateway.gateway import Gateway
    from src.utils import bee_client, receive_limits
    from src.utils.bee_client import BeeClient
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

RPCS = {} if IMPORT_ERROR else {**GATEWAY_RPCS, **SUCCESSION_RPCS}


# A call that skips blocks reads at most ``control.READ_AHEAD_BYTES`` before its parser.
MOST_BUFFERS = 0 if IMPORT_ERROR else READ_AHEAD_BYTES // CHUNK_SIZE + 3


def _carries_documents(message_type, seen=None) -> bool:
    """Whether a message of this type can hold a ``Descriptor`` or a ``Signed``."""
    if message_type is bytes:
        return True
    seen = set() if seen is None else seen

    def walk(descriptor):
        if descriptor in (celaut.Descriptor.DESCRIPTOR, celaut.Signed.DESCRIPTOR):
            return True
        if descriptor in seen:
            return False
        seen.add(descriptor)
        return any(walk(field.message_type) for field in descriptor.fields
                   if field.type == FieldDescriptor.TYPE_MESSAGE)

    return walk(message_type.DESCRIPTOR)


def _endless(index: int, taken: list):
    """A stream of one message that is far over the small limit and never ends."""
    yield buffer_pb2.Buffer(head=buffer_pb2.Buffer.Head(index=index), chunk=b"x" * CHUNK_SIZE)
    while len(taken) < 1000:
        taken.append(None)
        yield buffer_pb2.Buffer(chunk=b"x" * CHUNK_SIZE)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TableTests(unittest.TestCase):
    def test_only_the_directions_with_no_document_are_small(self):
        for rpc, shape in RPCS.items():
            # The node gets the Service of a GetService answer in Dir mode.
            answer = [shape.output[4]] if rpc == "GetService" else shape.output.values()
            self.assertEqual(
                receive_limits.request_inline_bytes(rpc) is None,
                any(_carries_documents(t) for t in shape.input.values()), f"request of {rpc}")
            self.assertEqual(
                receive_limits.answer_inline_bytes(rpc) is None,
                any(_carries_documents(t) for t in answer), f"answer of {rpc}")

    def test_the_table_names_only_rpcs(self):
        self.assertLessEqual(receive_limits._SMALL_REQUESTS | receive_limits._SMALL_ANSWERS,
                             set(RPCS))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RequestTests(unittest.TestCase):
    """Each handler of the node with a small request."""

    HANDLERS = ("StopService", "ModifyDeposit", "GetPeerInfo", "ListPeers",
                "GetReputationProofs", "GetObject", "GenerateDepositToken", "GetService",
                "GetMetrics", "GetClientMetrics")

    def _handler(self, rpc):
        if rpc == "Get":
            from src.gateway.extension_services import SuccessionsService
            return SuccessionsService().Get
        return getattr(Gateway(), rpc)

    def test_a_too_large_request_is_refused_while_it_arrives(self):
        self.assertEqual(set(self.HANDLERS) | {"Get"}, set(receive_limits._SMALL_REQUESTS))
        for rpc in sorted(receive_limits._SMALL_REQUESTS):
            with self.subTest(rpc=rpc):
                taken = []
                inputs = dict((RPCS.get(rpc) or succession_bee.SUCCESSION_RPCS[rpc]).input)
                client = next((i for i, t in inputs.items() if t is celaut.Client), None)
                payloads = [i for i in inputs if i != client]
                stream = _endless(min(payloads or inputs), taken)
                if client is not None and payloads:
                    # The Client is the first message, and the node identifies the caller.
                    stream = itertools.chain(bee.serialize_to_buffer(
                        message_iterator=[celaut.Client(client_id="c")], indices=inputs), stream)
                # StopService and ModifyDeposit put their own text before the error.
                with patch.object(client_gate, "require_caller", return_value="c"), \
                        self.assertRaisesRegex(Exception, "more than 65536 bytes"):
                    list(self._handler(rpc)(stream, Mock()))
                self.assertLess(len(taken), MOST_BUFFERS)

    def test_a_normal_request_is_read(self):
        sent = [celaut.Client(client_id="c" * 64), celaut.TokenMessage(token="t" * 64)]
        buffers = bee.serialize_to_buffer(message_iterator=sent,
                                          indices=rpc_input("StopService"))
        with patch.object(client_gate, "require_caller", return_value="c" * 64):
            request, caller = client_gate.parse_with_client(buffers, Mock(), method="StopService")
        self.assertEqual((request.token, caller.client_id), ("t" * 64, "c" * 64))

    def test_a_request_that_can_carry_documents_keeps_the_large_limit(self):
        sent = celaut.Signed(body=b"x" * (2 * receive_limits.SMALL_MESSAGE_BYTES))
        buffers = bee.serialize_to_buffer(message_iterator=[sent],
                                          indices=rpc_input("IntroducePeer"))
        with patch.object(client_gate, "require_caller", return_value="c"):
            got, _ = client_gate.parse_with_client(buffers, Mock(), method="IntroducePeer")
        self.assertEqual(got, sent)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class AnswerTests(unittest.TestCase):
    """Each call of the node with a small answer."""

    CALLS = {
        "StopService": lambda: BeeClient.stop_service(None, "t"),
        "ModifyDeposit": lambda: BeeClient.modify_deposit(None, celaut.Amount(n="1"), "t"),
        "PushReputationProof": lambda: BeeClient.push_reputation_proof(None, celaut.Signed(body=b"b")),
        "LocateShare": lambda: BeeClient.locate_share(
            None, Mock(to_request=lambda: celaut.ShareLocationRequest(name="n")), "c"),
        "IntroducePeer": lambda: BeeClient.introduce_peer(None, celaut.Signed(body=b"b")),
        "AssociateClient": lambda: BeeClient.associate_client(None, "c", celaut.Signed(body=b"b")),
        "GenerateDepositToken": lambda: BeeClient.generate_deposit_token(None, "c"),
        "Payable": lambda: BeeClient.payable(None, celaut.Payment(deposit_token="t"), "c"),
        "GetClientMetrics": lambda: BeeClient.get_client_metrics(None, "c"),
        "Push": lambda: BeeClient.push_succession(
            None, bee_client.succession_pb2.Succession(by_old=celaut.Signed(body=b"b"))),
        "GetService": lambda: list(BeeClient.get_service(None, celaut.Hash(value=b"h"))),
    }

    @staticmethod
    def _call(rpc, answer):
        class Stub:
            def __init__(self, channel):
                pass

            def __getattr__(self, name):
                return lambda request_iterator, timeout=None: answer

        with patch.object(bee_client.celaut_pb2_grpc, "GatewayStub", Stub), \
                patch.object(bee_client.succession_pb2_grpc, "SuccessionsStub", Stub):
            return AnswerTests.CALLS[rpc]()

    def test_a_too_large_answer_is_refused_while_it_arrives(self):
        self.assertEqual(set(self.CALLS), set(receive_limits._SMALL_ANSWERS))
        for rpc in sorted(self.CALLS):
            with self.subTest(rpc=rpc):
                taken = []
                index = min(RPCS[rpc].output)
                with self.assertRaises(MessageTooLarge):
                    self._call(rpc, _endless(index, taken))
                self.assertLess(len(taken), MOST_BUFFERS)

    def test_a_normal_answer_is_read(self):
        sent = celaut.Ack(accepted=False, reason="r" * 1000)
        buffers = bee.serialize_to_buffer(message_iterator=[sent],
                                          indices=rpc_output("IntroducePeer"))
        self.assertEqual(self._call("IntroducePeer", buffers), sent)


if __name__ == "__main__":
    unittest.main()
