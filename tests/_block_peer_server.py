"""A peer in its own process, with its own block directory, for tests of the block transport.

Usage: ``python -m tests._block_peer_server BLOCK_DIR [PACE_SECONDS]``

The process serves a Gateway with a Signed Peer for GetPeerInfo and ListPeers, a PoWRequired
for GenerateClient (the real handler; it prints the client_seed and a digest of the binding),
and a digest of what it receives in Payable and IntroducePeer. It prints
``PORT <n>`` when it is ready. It prints ``RECEIVED <rpc> <sha256 of the expanded bytes>``
for each Payable and IntroducePeer request, and ``RECEIVED GenerateClient <client_seed> <digest>``
for each GenerateClient request. ResolveNetwork is the real handler, for a node that knows one
peer of ``pow:ergo``. It prints ``RECEIVED ResolveNetwork <sha256 of the answer>``, and
``RECEIVED grant <ip:port> ...`` for a caller with no Client, which it takes as a local guest.
Payable and IntroducePeer ask the sender to skip the
blocks that the peer holds (the contract documents). It stops when its input closes.

``PACE_SECONDS`` makes the answers of GenerateClient and ResolveNetwork slow: the peer waits
that long after each buffer that it sends (ResolveNetwork: after the marker of a big block).
A real link needs time to carry a buffer. On loopback the sender can
send a whole block before the skip request of the receiver arrives, and then the size of the
answer depends on the speed of the machine. With a pace, the skip request always arrives
first.
"""
import hashlib
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from tests.config_bootstrap import load_example_config

load_example_config()

import grpc
from bee_rpc.utils import Enviroment, block_id_from_pointer, locate_block

from protos import celaut_pb2 as pb, celaut_pb2_grpc as rpc
from protos.gateway_bee import rpc_input
from src.gateway import client_gate, client_pow, gateway as gateway_module
from src.gateway.client_gate import parse_with_client, parse_with_client_skipping
from src.gateway.iterables import list_peers_iterable
from src.manager import networks, pow_networks
from src.utils import descriptor_block_index, descriptor_blocks, network_domain
from src.utils.bee_client import BeeClient
from tests.test_gossip import signed_peer


def serve_one_pow_peer() -> None:
    """The real ResolveNetwork, for a node that knows one Ergo node. Nothing leaves the process."""
    pow_networks.candidate_urls = lambda *args, **kwargs: ["http://203.0.113.5:9053"]
    pow_networks.ergo_peer_satisfies = lambda *args, **kwargs: True
    pow_networks.crawled_p2p_addresses = lambda: {}
    networks.enforce_network_policy = lambda *args, **kwargs: None
    networks.enforce_hidden_resolution = lambda *args, **kwargs: None
    networks.sc = Mock(**{"get_local_instance_envs.return_value": None,
                          "get_internal_father_id.return_value": ""})
    caller = {"client_id": ""}
    client_gate.require_caller = (
        lambda context, client: caller.update(client_id=client) or client or "local")
    resolve = networks.resolve_network_for_peer

    def resolve_network_for_peer(network, *args, **kwargs):
        guest = not caller["client_id"]
        declared = network_domain.local_form(network, kwargs["bibliography"], [])
        networks.declared_networks_of_caller = lambda ip: [declared] if guest else None
        networks.sc.get_local_instance_id_by_uri.return_value = "guest" if guest else None
        opened = []

        def allow(vmachine_id, instance, bibliography):
            opened.extend(f"{u.ip}:{u.port}" for slot in instance.uri_slot for u in slot.uri)
            return True

        networks.allow_connection_to_instance = allow
        resolution = resolve(network, *args, **kwargs)
        print("RECEIVED grant", *opened, flush=True)
        print("RECEIVED ResolveNetwork",
              hashlib.sha256(b"".join(descriptor_blocks.pieces(resolution))).hexdigest(), flush=True)
        return resolution

    gateway_module.resolve_network_for_peer = resolve_network_for_peer


def is_big(block) -> bool:
    block_id = block_id_from_pointer(block) or "-"
    location = locate_block(block_id)
    return (os.path.isdir(os.path.join(Enviroment.block_dir, block_id))
            or location is not None and location.length > 100_000)


def main(block_dir: str, pace: float = 0.0) -> None:
    Enviroment.block_dir = block_dir
    Enviroment.block_depth = 3
    # The peer has the contract documents in its files, so it can skip them in a request.
    descriptor_block_index.use()
    descriptor_block_index.build()
    peers = [signed_peer(identity_index=i) for i in range(2)]
    gateway_module.generate_full_node_peer_info = lambda fresh=False: peers[0]
    serve_one_pow_peer()
    list_peers_iterable.ListPeersIterable._peers = lambda self: iter(peers)
    def generate_client_or_pow_required(client_seed="", read_binding=None, **kwargs):
        # The real GenerateClient handler calls this. Print what it received.
        binding = read_binding() if read_binding else None
        mark = hashlib.sha256(binding.SerializeToString()).hexdigest() if binding else "-"
        print("RECEIVED GenerateClient", client_seed or "-", mark, flush=True)
        return client_pow.required_message("c" * 32, 3, expires_at=1600, issued_at=1000)

    gateway_module.generate_client_or_pow_required = generate_client_or_pow_required

    class Peer(gateway_module.Gateway):
        def GenerateClient(self, request_iterator, context, **kwargs):
            for buffer in super().GenerateClient(request_iterator, context, **kwargs):
                yield buffer
                time.sleep(pace)

        def ResolveNetwork(self, request_iterator, context, **kwargs):
            for buffer in super().ResolveNetwork(request_iterator, context, **kwargs):
                yield buffer
                # This answer has many blocks. A wait for each one is too long.
                if buffer.HasField("block") and is_big(buffer.block):
                    time.sleep(pace)

        def Payable(self, request_iterator, context, **kwargs):
            payment, _ = yield from parse_with_client_skipping(
                request_iterator, context, method="Payable")
            print("RECEIVED Payable", hashlib.sha256(payment.SerializeToString()).hexdigest(),
                  flush=True)
            yield from BeeClient.respond()

        def IntroducePeer(self, request_iterator, context, **kwargs):
            peer, caller = yield from parse_with_client_skipping(
                request_iterator, context, method="IntroducePeer")
            if not caller.client_id:
                raise Exception("IntroducePeer needs a Client.")
            print("RECEIVED IntroducePeer", hashlib.sha256(peer.SerializeToString()).hexdigest(),
                  flush=True)
            yield from BeeClient.respond(pb.Ack(accepted=True))

    server = grpc.server(ThreadPoolExecutor(max_workers=8))
    rpc.add_GatewayServicer_to_server(Peer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    print("PORT", port, flush=True)
    sys.stdin.read()
    server.stop(0).wait()


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 0.0)
