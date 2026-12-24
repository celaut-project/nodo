"""AbstractInputServiceIterable's client_id gate (issue #428) must not depend on
message arrival order.

A Client can legitimately arrive anywhere in this envelope -- client_gate's own
contract says so, and every other gated RPC in this codebase honours it. The base
class used to check for a caller the instant the service looked ready to serve,
which meant a caller that sent its resolving Hash before its Client got refused for
an id it was still in the middle of sending. These pin the fix: the check defers
instead of refusing outright when no client_id has arrived *yet*, and only becomes a
real refusal once the stream actually ends without one ever showing up.
"""
import os
import tempfile
import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from bee_rpc import client as bee
    from bee_rpc.utils import Enviroment
    from protos import celaut_pb2
    from protos import registry_pb2
    from protos.gateway_bee import StartService_input_indices
    from src.gateway.client_gate import ClientRequired
    from tests._block_receive import removal_can_run
    import src.gateway.iterables.abstract_input_service_iterable as aisi
    from src.gateway.iterables.abstract_input_service_iterable import AbstractInputServiceIterable
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


class _Context:
    def peer(self) -> str:
        return "ipv4:9.9.9.9:4442"


class _RecordingIterable(AbstractInputServiceIterable):
    def __init__(self, request_iterator, context):
        super().__init__(request_iterator, context)
        self.generate_calls = 0

    def generate(self):
        self.generate_calls += 1
        return
        yield  # pragma: no cover - makes this a generator function, never reached


def _request(messages):
    return iter(list(bee.serialize_to_buffer(
        message_iterator=messages, indices=dict(StartService_input_indices)
    )))


def _fake_require_caller(context, client_id):
    if client_id == "known":
        return client_id
    raise ClientRequired("no usable identity")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RefusedServiceTests(unittest.TestCase):
    """A service that the node refuses leaves no file of the receive."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = directory.name + "/"
        patcher = patch.object(Enviroment, "cache_dir", self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _refused(self, messages, found, reason):
        service = celaut_pb2.Service(
            bibliography=[celaut_pb2.Descriptor(
                parts=[celaut_pb2.Descriptor.Part(text=b"a service")])])
        buffers = _request(messages + [service])
        with patch.object(aisi, "find_service_hash", return_value=(found, False)), \
                patch.object(aisi, "add_wanted"), \
                patch.object(aisi, "require_caller", side_effect=_fake_require_caller):
            with self.assertRaisesRegex(Exception, reason):
                list(_RecordingIterable(buffers, _Context()))
        self.assertEqual([name for _, _, names in os.walk(self.cache) for name in names], [])

    def test_a_service_with_no_usable_hash(self):
        self._refused([], None, "No service hash")

    def test_two_ids_of_one_hash_type(self):
        ids = [celaut_pb2.Hash(type=b"t", value=b"a"), celaut_pb2.Hash(type=b"t", value=b"b")]
        self._refused(ids, "a" * 64, "Two ids of one hash type")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ClientOrderIndependenceTests(unittest.TestCase):
    def setUp(self):
        # A hash that "resolves" immediately, as if it were already on the local
        # registry -- the case that flips service_saved on the very first message,
        # before a Client sent afterward would have had any chance to arrive.
        patcher = patch.object(aisi, "find_service_hash", return_value=("known-hash", True))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _hash(self):
        # A bare Hash, as the contract sends it. generate() is mocked, and a node that
        # has no local record of the service uses the ids that came with the request.
        return celaut_pb2.Hash(type=b"t", value=b"v")

    def test_a_client_sent_after_the_resolving_hash_still_succeeds(self):
        messages = [self._hash(), celaut_pb2.Client(client_id="known")]
        with patch.object(aisi, "require_caller", side_effect=_fake_require_caller):
            it = _RecordingIterable(_request(messages), _Context())
            list(it)
        self.assertEqual(it.generate_calls, 1)
        self.assertEqual(it.client_id, "known")

    def test_a_client_sent_before_the_resolving_hash_works_as_before(self):
        messages = [celaut_pb2.Client(client_id="known"), self._hash()]
        with patch.object(aisi, "require_caller", side_effect=_fake_require_caller):
            it = _RecordingIterable(_request(messages), _Context())
            list(it)
        self.assertEqual(it.generate_calls, 1)

    def test_no_client_ever_sent_refuses_at_the_end_not_mid_stream(self):
        messages = [self._hash()]
        with patch.object(aisi, "require_caller", side_effect=_fake_require_caller):
            it = _RecordingIterable(_request(messages), _Context())
            with self.assertRaises(ClientRequired):
                list(it)
        self.assertEqual(it.generate_calls, 0)

    def test_an_unrecognized_client_id_is_still_a_real_refusal_immediately(self):
        # Unlike "none yet", a client_id that arrived and was wrong is a final
        # answer -- must not be treated as "might still be coming".
        messages = [self._hash(), celaut_pb2.Client(client_id="not-known")]
        with patch.object(aisi, "require_caller", side_effect=_fake_require_caller):
            it = _RecordingIterable(_request(messages), _Context())
            with self.assertRaises(ClientRequired):
                list(it)
        self.assertEqual(it.generate_calls, 0)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class BlockReceiveTests(unittest.TestCase):
    """No removal of blocks runs from the receive of a service to its store (nodo#858)."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        blocks = os.path.join(directory.name, "blocks") + os.sep
        os.makedirs(blocks)
        for name, value in (("cache_dir", directory.name + "/"), ("block_dir", blocks)):
            patcher = patch.object(Enviroment, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run(self, found, services):
        """The stores and the answer of a request, each with whether the lock was held."""
        held = []

        class Iterable(_RecordingIterable):
            def generate(self):
                held.append(("answer", not removal_can_run()))
                yield from super().generate()

        def save_service(**_):
            held.append(("store", not removal_can_run()))
            return True

        service = celaut_pb2.Service(
            bibliography=[celaut_pb2.Descriptor(
                parts=[celaut_pb2.Descriptor.Part(text=b"a service")])])
        messages = [celaut_pb2.Client(client_id="known"),
                    celaut_pb2.Hash(type=b"t", value=b"v")] + [service] * services
        with patch.object(aisi, "find_service_hash", return_value=("a" * 64, found)), \
                patch.object(aisi, "save_service", side_effect=save_service), \
                patch.object(aisi.service_canonical, "verify_received_id"), \
                patch.object(aisi.service_canonical, "enforce_spec_path"), \
                patch.object(aisi.service_canonical, "enforce_bibliography_path"), \
                patch.object(aisi, "require_caller", side_effect=_fake_require_caller):
            list(Iterable(_request(messages), _Context()))

        self.assertTrue(removal_can_run())
        return held

    def test_the_lock_is_held_at_the_store_and_not_during_the_answer(self):
        held = self._run(found=False, services=1)

        self.assertEqual(held, [("store", True), ("answer", False)])

    def test_each_service_of_one_request_is_stored_with_the_lock(self):
        # The node has the service, so it answers before it reads the two that follow.
        held = self._run(found=True, services=2)

        self.assertEqual(held, [("answer", False), ("store", True), ("store", True)])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MissingServiceTests(unittest.TestCase):
    """Neither side has the service: the node refuses with an error, never with silence."""

    def _run(self, messages, found, may_want=True):
        from src.core_services import source_application

        iterable = _RecordingIterable(_request(messages), _Context())
        with patch.object(aisi, "find_service_hash", return_value=found), \
                patch.object(aisi, "add_wanted") as wanted, \
                patch.object(aisi, "require_caller", _fake_require_caller), \
                patch.object(source_application, "caller_may_want", return_value=may_want) as counted:
            with self.assertRaises(Exception) as caught:
                list(iterable)
        self.counted = counted
        return str(caught.exception), wanted, iterable

    def test_a_hash_the_node_does_not_hold_is_refused_and_wanted(self):
        hash_message = celaut_pb2.Hash(type=b"t", value=b"v")
        reason, wanted, iterable = self._run(
            [hash_message, celaut_pb2.Client(client_id="known")], ("missing-hash", False)
        )
        self.assertIn("does not have the service missing-hash", reason)
        wanted.assert_called_once_with("missing-hash", from_sources=True)
        self.counted.assert_called_once_with("known")
        self.assertEqual(iterable.generate_calls, 0)

    # Audit N5: a hash-only request reached add_wanted, and so the download from the published
    # sources, with no check of the caller.

    def test_a_caller_that_the_node_does_not_know_makes_it_ask_its_peers_only(self):
        hash_message = celaut_pb2.Hash(type=b"t", value=b"v")
        for messages in ([hash_message], [hash_message, celaut_pb2.Client(client_id="not-known")]):
            reason, wanted, _ = self._run(messages, ("missing-hash", False))
            wanted.assert_called_once_with("missing-hash", from_sources=False)
            self.counted.assert_not_called()

    def test_a_known_caller_over_its_limit_of_wants_makes_it_ask_its_peers_only(self):
        hash_message = celaut_pb2.Hash(type=b"t", value=b"v")
        reason, wanted, _ = self._run(
            [hash_message, celaut_pb2.Client(client_id="known")], ("missing-hash", False), may_want=False
        )
        wanted.assert_called_once_with("missing-hash", from_sources=False)

    def test_a_request_with_no_usable_hash_is_refused(self):
        hash_message = celaut_pb2.Hash(type=b"other", value=b"v")
        reason, wanted, _ = self._run(
            [hash_message, celaut_pb2.Client(client_id="known")], (None, False)
        )
        self.assertIn("no hash of the type this node uses", reason)
        wanted.assert_not_called()



if __name__ == "__main__":
    unittest.main()
