"""The daemon of one node of the two-node test: the real gateway on loopback.

Usage: ``python -m tests._two_node_server ROOT INDEX``

It serves as ``src/serve.py`` does, with no firewall, bridge or plaintext port. It reads lines
from its input: ``tick`` does one pass of the maintenance loop of the node. It stops when its
input closes. It writes the file ``ready`` in ROOT when it serves.
"""
import os
import sys

from tests import _two_node_env


def main(root: str, index: int) -> None:
    port = _two_node_env.load(root, index)

    from concurrent import futures

    import grpc

    from protos import celaut_pb2_grpc
    from src.gateway import extension_services
    from src.gateway.gateway import Gateway
    from src.identity.grpc_transport import NO_COMPRESSION_OPTIONS, server_credentials
    from src.manager import maintain
    from src.payment_system import payment_process
    from src.gateway.store_full import DescriptorStoreFullInterceptor

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=16),
                         interceptors=[DescriptorStoreFullInterceptor()],
                         options=NO_COMPRESSION_OPTIONS)
    celaut_pb2_grpc.add_GatewayServicer_to_server(Gateway(), server)
    extension_services.add_to_server(server)
    assert server.add_secure_port(f"127.0.0.1:{port}", server_credentials()) == port
    payment_process.init_interfaces()
    server.start()
    open(os.path.join(root, "ready"), "w").close()

    # The pass reads the reputation of each peer from the explorer of Ergo, also with no
    # ledger in the configuration. A test must not go outside loopback.
    maintain.onchain_reputation_tick = lambda: None

    ticks = 0
    for line in sys.stdin:
        if line.strip() == "tick":
            maintain._manager_pass(0)
            ticks += 1
            with open(os.path.join(root, "ticks"), "w", encoding="utf-8") as f:
                f.write(str(ticks))
    server.stop(0).wait()


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
