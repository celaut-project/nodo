"""A node in its own process, with its own registry and block directory, for tests that send and
get a service.

Usage: ``python -m tests._service_peer_server ROOT [PACE_SECONDS]``

``ROOT`` has the directories ``cache``, ``blocks``, ``registry`` and ``metadata``. GetService is
the real handler. StartService reads and stores the service with the real code, and it answers
with a token: it starts nothing. The process prints ``PORT <n>`` when it is ready. It stops when
its input closes.

``PACE_SECONDS`` is the time that GetService waits after the marker of a block. On loopback the
sender can send a whole block before the skip request arrives (``_block_peer_server``).
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from tests.config_bootstrap import load_example_config

load_example_config()

import grpc
from bee_rpc.client import MAX_BLOCK_NESTING
from bee_rpc.utils import modify_env

from protos import celaut_pb2 as pb, celaut_pb2_grpc as rpc
from protos.gateway_bee import rpc_output
from src.gateway import gateway as gateway_module, utils as gateway_utils
from src.gateway.iterables import abstract_input_service_iterable, get_service_iterable
from src.utils import partial_service, utils
from src.utils.bee_client import BeeClient


class StartIterable(abstract_input_service_iterable.AbstractInputServiceIterable):
    def generate(self):
        yield from BeeClient.respond(indices=rpc_output("StartService"),
                                     message_iterator=iter([pb.ServiceInstance(token="started")]))


def main(root: str, pace: float = 0.0) -> None:
    def directory(name):
        return os.path.join(root, name) + os.sep

    modify_env(cache_dir=directory("cache"), block_dir=directory("blocks"),
               block_depth=MAX_BLOCK_NESTING)
    for module in (gateway_utils, abstract_input_service_iterable, utils, partial_service):
        module.REGISTRY = directory("registry")
        module.METADATA_REGISTRY = directory("metadata")
    partial_service.BLOCKDIR = directory("blocks")
    for module in (abstract_input_service_iterable, get_service_iterable):
        module.require_caller = lambda context, client: None

    class Peer(gateway_module.Gateway):
        def StartService(self, request_iterator, context, **kwargs):
            yield from StartIterable(request_iterator, context)

        def GetService(self, request_iterator, context, **kwargs):
            for buffer in super().GetService(request_iterator, context, **kwargs):
                yield buffer
                if buffer.HasField("block"):
                    time.sleep(pace)

    server = grpc.server(ThreadPoolExecutor(max_workers=8))
    rpc.add_GatewayServicer_to_server(Peer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    print("PORT", port, flush=True)
    sys.stdin.read()
    server.stop(0).wait()


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 0.0)
