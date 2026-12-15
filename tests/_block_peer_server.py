"""A peer in its own process, with its own block directory, for tests of the block transport.

Usage: ``python -m tests._block_peer_server BLOCK_DIR``

The process serves a Gateway with a Signed Peer for GetPeerInfo and ListPeers, a PoWRequired
for GenerateClient, and a digest of what it receives in Payable and IntroducePeer. It prints
``PORT <n>`` when it is ready. It prints ``RECEIVED <rpc> <sha256 of the expanded bytes>``
for each Payable and IntroducePeer request. It stops when its input closes.
"""
import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor

from tests.config_bootstrap import load_example_config

load_example_config()

import grpc
from bee_rpc.utils import Enviroment

from protos import celaut_pb2 as pb, celaut_pb2_grpc as rpc
from protos.gateway_bee import rpc_input
from src.gateway import client_pow, gateway as gateway_module
from src.gateway.client_gate import parse_with_client
from src.gateway.iterables import list_peers_iterable
from src.utils.bee_client import BeeClient
from tests.test_gossip import signed_peer


def main(block_dir: str) -> None:
    Enviroment.block_dir = block_dir
    Enviroment.block_depth = 3
    peers = [signed_peer(identity_index=i) for i in range(2)]
    gateway_module.generate_full_node_peer_info = lambda fresh=False: peers[0]
    gateway_module.require_caller = lambda context, client: None
    list_peers_iterable.require_caller = lambda context, client: None
    list_peers_iterable.ListPeersIterable._peers = lambda self: iter(peers)
    gateway_module.generate_client_or_pow_required = (
        lambda **kwargs: client_pow.required_message("c" * 32, 3))

    class Peer(gateway_module.Gateway):
        def Payable(self, request_iterator, context, **kwargs):
            payment, _ = parse_with_client(request_iterator, method="Payable")
            print("RECEIVED Payable", hashlib.sha256(payment.SerializeToString()).hexdigest(),
                  flush=True)
            yield from BeeClient.respond()

        def IntroducePeer(self, request_iterator, context, **kwargs):
            peer, _ = parse_with_client(request_iterator, method="IntroducePeer")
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
    main(sys.argv[1])
