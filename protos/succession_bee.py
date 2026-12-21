"""What each RPC of ``celaut.succession.Succession`` carries (``contract/extensions/succession.proto``).

As for the Gateway (``gateway_bee``), the two RPCs have the same gRPC signature (a stream of
``buffer.Buffer`` each way), so which message bee-rpc carries at which head index is protocol.

A ``Succession`` goes as one object. The body of each of its two ``Signed`` goes as a block, with
the documents of its scheme as blocks inside it, so that a node that holds them does not receive
them again (``src/utils/succession_wire.py``).
"""
from typing import Dict, Final

from protos import celaut_pb2, succession_pb2
from protos.gateway_bee import GatewayRpc, _objects

SUCCESSION_RPCS: Final[Dict[str, GatewayRpc]] = {
    "Get": GatewayRpc(
        input={1: celaut_pb2.Client},
        output={1: succession_pb2.Succession},
        auth="client",
    ),
    "Push": GatewayRpc(
        input={1: succession_pb2.Succession, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Ack},
        auth="client",
    ),
}


# The mode in which the node reads each index of the request of ``Push`` (as
# ``gateway_bee.StartService_input_message_mode`` does for StartService). The ``Succession`` is
# read as a ``Dir`` (``False``): its bodies are blocks, and bee-rpc does not rebuild a block that
# sits inside a field of a message in message mode. The ``Client`` is a small message (``True``).
Push_input_message_mode: Final[Dict[int, bool]] = {1: False, 2: True}


def rpc_line(method: str) -> str:
    """The value of the line ``rpc.<method>`` of the layer celaut-succession."""
    rpc = SUCCESSION_RPCS[method]
    return (
        f"the client sends objects with these types: {_objects(rpc.input)}; "
        f"the server sends objects with these types: {_objects(rpc.output)}; "
        f"the authentication is auth.{rpc.auth}"
    )


def rpc_input(method: str) -> Dict[int, type]:
    """A fresh copy of the request indices of ``method`` (bee_rpc writes into the dict)."""
    return dict(SUCCESSION_RPCS[method].input)


def rpc_output(method: str) -> Dict[int, type]:
    """A fresh copy of the response indices of ``method``."""
    return dict(SUCCESSION_RPCS[method].output)
