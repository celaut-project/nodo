"""What each RPC of ``celaut.succession.Succession`` carries (``contract/extensions/succession.proto``).

As for the Gateway (``gateway_bee``), the two RPCs have the same gRPC signature (a stream of
``buffer.Buffer`` each way), so which message bee-rpc carries at which head index is protocol.

A ``Succession`` does not go as one object. Its two ``Signed`` go one after the other at the
same index, the one of the old key first, so that each ``Signed`` can go as blocks by hash
(``src/utils/descriptor_blocks.py``): the documents of a signature scheme are most of the bytes
and a node that holds them does not receive them again. bee-rpc gives the index by the type of
the object, so the two objects of one type are told apart by their order.
The layer ``celaut-succession`` announces it: ``contract/scripts/gateway.py`` writes its
``rpc.*`` lines from this table, and the server and the client read the same table.
"""
from typing import Dict, Final

from protos import celaut_pb2
from protos.gateway_bee import GatewayRpc, _objects

SUCCESSION_RPCS: Final[Dict[str, GatewayRpc]] = {
    "Get": GatewayRpc(
        input={1: celaut_pb2.Client},
        output={1: celaut_pb2.Signed},
        auth="client",
    ),
    "Push": GatewayRpc(
        input={1: celaut_pb2.Signed, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Ack},
        auth="client",
    ),
}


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
