"""End-to-end block-skip test for `GetService`: real gRPC server, real bee_rpc framing.

``test_service_tunnel_e2e.py`` is the precedent for testing a seam like this one for
real rather than through a mock: the parts that broke historically are the ones no
unit test of either side alone can exercise.

Issue #371: a receiver that already held a block used to get it pushed at it in full
over the wire and drop it on the floor -- deduplication saved disk, never bandwidth.
`bee_rpc.control.StreamControl` is the channel that lets the receiver say "I already
have this one" mid-stream, and the sender honour it; `client_grpc(..., block_skip=True)`
and `GetServiceIterable`'s own `StreamControl` are what nodo now wires it through. This
asserts the number of bytes that actually crossed the wire, not just that nothing broke
-- "everything still works, only slower" is exactly the failure mode a behavioural test
would miss.
"""
import os
import shutil
import tempfile
import unittest
from concurrent import futures
from unittest.mock import patch

IMPORT_ERROR = None
try:
    import grpc
    from bee_rpc import block_builder
    from bee_rpc.client import client_grpc
    from bee_rpc.control import skip_buffer
    from bee_rpc.utils import Enviroment, modify_env, block_pointer

    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from protos import celaut_pb2_grpc
    from protos.gateway_bee import GetService_output_message_mode, rpc_input, rpc_output

    from tests.config_bootstrap import load_example_config
    load_example_config()

    from src.identity.node_identity import get_node_public_key_hex
    from src.identity.grpc_transport import node_channel, server_credentials
    from src.identity.tls_identity import certificate_and_key
    from src.gateway.gateway import Gateway
    from src.gateway.iterables import get_service_iterable
    from src.gateway.iterables.get_service_iterable import GetServiceIterable
    from src.utils.hashing import get_configured_hash_id
    import src.gateway.utils as gateway_utils
    import src.gateway.iterables.abstract_input_service_iterable as abstract_input_service_iterable
    import src.utils.utils as nodo_utils
    import src.packers.zip_with_dockerfile as packer
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    grpc = None  # type: ignore[assignment]

RPC_TIMEOUT_S = 10.0
# Comfortably over any chunking/inlining threshold, and large enough that "the
# block was resent" and "it wasn't" are not the same order of magnitude as the
# handful of small control messages a call exchanges either way.
SHARED_BLOCK_SIZE = 300_000


class _ByteCountingInterceptor(grpc.StreamStreamClientInterceptor if grpc else object):
    """Sums the wire size of every response `Buffer` a call actually receives."""

    def __init__(self):
        self.response_bytes = 0
        self.response_count = 0

    def intercept_stream_stream(self, continuation, client_call_details, request_iterator):
        call = continuation(client_call_details, request_iterator)

        def counting():
            for response in call:
                self.response_bytes += response.ByteSize()
                self.response_count += 1
                yield response

        return counting()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class GetServiceBlockSkipEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="get-service-skip-")
        self.addCleanup(shutil.rmtree, self.root, True)

        self.blocks = os.path.join(self.root, "blocks") + os.sep
        self.cache = os.path.join(self.root, "cache") + os.sep
        os.makedirs(self.blocks)
        os.makedirs(self.cache)
        modify_env(cache_dir=self.cache, block_dir=self.blocks)
        self.addCleanup(modify_env, cache_dir=packer.CACHE, block_dir=packer.BLOCKDIR)

        self.registry = os.path.join(self.root, "registry") + os.sep
        self.metadata_registry = os.path.join(self.root, "metadata") + os.sep
        os.makedirs(self.registry)
        os.makedirs(self.metadata_registry)
        # Three modules each bound their own module-level REGISTRY/METADATA_REGISTRY
        # from config at import time (find_service_hash, service_extended,
        # save_service all read their own copy) -- every one has to be redirected,
        # or the servicer finds nothing under the hash this test registers.
        for module in (gateway_utils, abstract_input_service_iterable, nodo_utils):
            original_registry, original_metadata = module.REGISTRY, module.METADATA_REGISTRY
            self.addCleanup(setattr, module, "REGISTRY", original_registry)
            self.addCleanup(setattr, module, "METADATA_REGISTRY", original_metadata)
            module.REGISTRY = self.registry
            module.METADATA_REGISTRY = self.metadata_registry

        self.hash_id = get_configured_hash_id()

        # GetService now requires a client_id unless the caller is a local instance
        # (issue #428); this test dials its own server, i.e. is that instance, but the
        # fixture carries no `local_instances` row to prove it with a real lookup, so
        # the lookup itself is stood in for instead.
        local_instance_patcher = patch(
            "src.gateway.client_gate.get_internal_service_id_by_uri", return_value="self"
        )
        local_instance_patcher.start()
        self.addCleanup(local_instance_patcher.stop)

        # The process keeps one TLS certificate. Another test can change the identity of
        # the node, and the server would then show the certificate of the old identity.
        certificate_and_key.cache_clear()
        self.addCleanup(certificate_and_key.cache_clear)

        self.grpc_server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        celaut_pb2_grpc.add_GatewayServicer_to_server(Gateway(), self.grpc_server)
        gateway_port = self.grpc_server.add_secure_port("127.0.0.1:0", server_credentials())
        self.grpc_server.start()
        self.addCleanup(self.grpc_server.stop, None)
        self.gateway = f"127.0.0.1:{gateway_port}"
        self.peer_id = get_node_public_key_hex()

    def _channel(self, interceptor=None) -> grpc.Channel:
        channel = node_channel(self.gateway, expected_peer_id=self.peer_id)
        self.addCleanup(channel.close)
        return grpc.intercept_channel(channel, interceptor) if interceptor else channel

    def _register_service(self, service_hash: str, big_block_hash: bytes, entry: str) -> None:
        """A minimal service whose container references `big_block_hash`, on disk
        exactly where `GetService` looks for one: a multiblock directory under
        `REGISTRY`, with the per-file pointer to the shared block still in it
        (not expanded -- see `container_filesystem.py` for why that distinction
        matters when the tree is read back)."""
        service = celaut.Service()
        service.container.filesystem = block_pointer(block_id=big_block_hash).SerializeToString()
        service.container.init.entry_path.append(entry)
        _, cache_dir = block_builder.build_multiblock(
            pf_object_with_block_pointers=service,
            blocks=[big_block_hash],
        )
        metadata = registry_pb2.Metadata(
            hashtag=registry_pb2.Metadata.HashTag(
                hash=[celaut.Hash(type=self.hash_id, value=bytes.fromhex(service_hash))]
            )
        )
        self.assertTrue(
            gateway_utils.save_service(metadata=metadata, service_dir=cache_dir, service_hash=service_hash)
        )

    def _fetch(self, service_hash: str, *, block_skip: bool, interceptor=None) -> list:
        stub = celaut_pb2_grpc.GatewayStub(self._channel(interceptor))
        _hash = celaut.Hash(type=self.hash_id, value=bytes.fromhex(service_hash))
        # GetServiceIterable now waits for both a Client and a resolving Hash (in
        # whichever order) before it stops reading the request, falling back to
        # whatever it has after simple_rpc_timeout_seconds() -- so a real Client
        # has to be on the wire here (this test's setUp exempts it from
        # require_caller by IP regardless of client_id's value) or every fetch
        # would eat that whole timeout instead of resolving immediately. An empty
        # client_id would not do: protobuf serializes an all-default Client to zero
        # bytes, which bee_rpc's framing cannot tell apart from no message at all.
        return list(
            client_grpc(
                method=stub.GetService,
                indices_serializer=rpc_input("GetService"),
                input=[celaut.Client(client_id="test-fixture"), _hash],
                indices_parser=rpc_output("GetService"),
                partitions_message_mode_parser=dict(GetService_output_message_mode),
                block_skip=block_skip,
                timeout=RPC_TIMEOUT_S,
            )
        )

    def test_a_block_the_receiver_already_holds_is_not_resent(self):
        big_path = os.path.join(self.root, "big.bin")
        with open(big_path, "wb") as f:
            f.write(os.urandom(SHARED_BLOCK_SIZE))
        # Creating it here is what "the receiver already has this content" means in
        # this test: client and server share one process and one block directory,
        # the same way two real nodes each already hold a block they built or
        # fetched independently -- what differs between the two fetches below is
        # only whether the *call* is told to say so.
        big_hash, _ = block_builder.create_block(file_path=big_path, copy=True)

        service_hash = "aa" * 20
        self._register_service(service_hash, big_hash, "/entry")

        # Baseline: block-skip off. This is issue #371's actual bug, reproduced --
        # the block is on both ends already, and the full body crosses the wire
        # anyway, because nothing on either side says otherwise.
        baseline = _ByteCountingInterceptor()
        without_skip = self._fetch(service_hash, block_skip=False, interceptor=baseline)
        self.assertTrue(any(hasattr(item, "dir") for item in without_skip))
        self.assertGreaterEqual(
            baseline.response_bytes, SHARED_BLOCK_SIZE,
            f"test setup is not exercising the bug: only {baseline.response_bytes} bytes "
            f"arrived for a {SHARED_BLOCK_SIZE}-byte shared block even with skip off"
        )

        # Same service, same shared block, only `block_skip=True` differs.
        #
        # Skipping is a race by design: the skip request is sent once the response
        # starts to parse, so a server that has already streamed the block when it
        # arrives has nothing left to skip. On an idle machine the request wins; on a
        # busy one (the rest of the suite's threads) it sometimes loses. What the
        # feature promises is that it *can* save the block, so it is allowed a few
        # tries -- a skip that never works still fails all of them.
        attempts = []
        for _ in range(5):
            skipped = _ByteCountingInterceptor()
            with_skip = self._fetch(service_hash, block_skip=True, interceptor=skipped)
            self.assertTrue(any(hasattr(item, "dir") for item in with_skip))
            attempts.append(skipped.response_bytes)
            if skipped.response_bytes < SHARED_BLOCK_SIZE:
                break

        self.assertLess(
            min(attempts), SHARED_BLOCK_SIZE,
            f"the shared block was resent every time: {attempts} bytes on the wire "
            f"for a {SHARED_BLOCK_SIZE}-byte shared block, no smaller than the "
            f"{baseline.response_bytes}-byte baseline with skip off"
        )

    def test_a_skip_request_during_the_report_does_not_end_the_call(self):
        """The last requests of the caller can arrive when the whole service is sent. The
        handler then adds the lengths of the skipped blocks, for the log."""
        iterable = GetServiceIterable(iter(()), None)
        request = iter([celaut.Hash(type=b"x", value=b"y")])
        iterable.control.observe(skip_buffer("aa" * 32))

        def length(block_id):
            iterable.control.observe(skip_buffer("bb" * 32))
            return 1

        with patch.multiple(
                get_service_iterable, find_service_hash=lambda message: ("cc" * 32, None),
                read_caller=lambda *args: (None, request), is_partial=lambda service: False,
                read_metadata_from_disk=lambda service_hash: None,
                service_extended=lambda **kwargs: iter(()), get_expanded_block_length=length), \
                patch.object(get_service_iterable.BeeClient, "parse", return_value=request):
            self.assertEqual(list(iterable), [])
        self.assertTrue(iterable.control.should_skip("bb" * 32))


if __name__ == "__main__":
    unittest.main()
