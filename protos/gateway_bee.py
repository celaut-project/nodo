from typing import Dict, Final, NamedTuple

from bee_rpc import buffer_pb2

from protos import celaut_pb2, pack_pb2, registry_pb2

StartService_input_indices = {
    1: celaut_pb2.Client,
    2: celaut_pb2.RecursionGuard,
    3: celaut_pb2.Configuration,
    4: celaut_pb2.Hash,
    5: celaut_pb2.Service,
    6: celaut_pb2.StartReference,
}
StartService_input_message_mode = {1: True, 2: True, 3: True, 4: True, 5: False, 6: True}

# GetService answers with the StartService envelope's 4/5 (see GATEWAY_RPCS), and
# bee-rpc wants a message mode for exactly the indices it parses: the Service, index 5,
# is stored as a Dir.
GetService_output_message_mode = {4: True, 5: False}

# GenerateClient answers with one of two messages (issue #361), so both ends need the
# same index for each: bee-rpc numbers a lone message 1 by itself, which would put a
# Client and a PoWRequired on the same index and leave the caller unable to tell which
# it received.
GenerateClient_output_indices = {
    1: celaut_pb2.Client,
    2: celaut_pb2.PoWRequired,
}

PackOutput_indices = {
    1: pack_pb2.PackOutputServiceId,
    # The local record of the service (registry.proto), at the index of the old
    # celaut.Metadata. It is not part of the contract.
    2: registry_pb2.Metadata,
    3: pack_pb2.Service,
    4: pack_pb2.PackOutputError
}


# ---------------------------------------------------------------------------------
# What each Gateway RPC carries, in one place.
#
# Every Gateway RPC has the same gRPC signature (a stream of buffer.Buffer each way),
# so what a method actually takes and returns is not in celaut.proto at all: it is
# which message type bee-rpc carries at which head index, in each direction. Both ends
# have to agree on it byte for byte, which makes it protocol -- and it is declared as
# such in what every address announces: the celaut-gateway layer, whose rpc.* lines
# contract/scripts/gateway.py writes from this table (rpc_line). The server
# (src/gateway) and the client (src/utils/bee_client.py) read the table below, and
# tests/test_gateway_rpcs_match_descriptor.py checks that it gives the lines of the layer.
#
# ``auth`` is how the method identifies its caller:
#   client             a Client at index 2 next to the payload at 1 (client_gate)
#   token              a bearer token inside the payload (an instance token)
#   token+client       an instance token in the payload and a Client at index 2. The
#                      Client is read only when the instance's father is a client: then
#                      it must be that father (client_gate.require_father). Any other
#                      father -- an instance, a node -- leaves the token as the only
#                      credential
#   local-address      the caller's address must be a local instance of the node
#   none               nobody is identified (GenerateClient, which mints the Client)
#
# A message that a node signs travels as a Signed.
# ---------------------------------------------------------------------------------

class GatewayRpc(NamedTuple):
    input: Dict[int, type]
    output: Dict[int, type]
    auth: str


AUTH_KINDS: Final = ("client", "token", "token+client", "local-address", "none")

GATEWAY_RPCS: Final[Dict[str, GatewayRpc]] = {
    "StartService": GatewayRpc(
        input=StartService_input_indices,
        output={1: celaut_pb2.ServiceInstance},
        auth="client",
    ),
    "StopService": GatewayRpc(
        input={1: celaut_pb2.TokenMessage, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Refund},
        auth="token+client",
    ),
    "ModifyDeposit": GatewayRpc(
        input={1: celaut_pb2.ModifyDepositInput, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Ack},
        auth="token+client",
    ),
    "GetPeerInfo": GatewayRpc(
        input={1: celaut_pb2.Client},
        output={1: celaut_pb2.Signed},
        auth="client",
    ),
    "ListPeers": GatewayRpc(
        input={1: celaut_pb2.Client},
        output={1: celaut_pb2.Signed},
        auth="client",
    ),
    "GetReputationProofs": GatewayRpc(
        input={1: celaut_pb2.Client},
        output={1: celaut_pb2.Signed},
        auth="client",
    ),
    "PushReputationProof": GatewayRpc(
        input={1: celaut_pb2.Signed, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Ack},
        auth="client",
    ),
    "GetObject": GatewayRpc(
        input={1: celaut_pb2.Hash, 2: celaut_pb2.Client},
        output={0: bytes},
        auth="client",
    ),
    "ResolveNetwork": GatewayRpc(
        input={1: celaut_pb2.NetworkResolutionRequest, 2: celaut_pb2.Client},
        output={1: celaut_pb2.ConfigurationFile.NetworkResolution},
        auth="client",
    ),
    "LocateShare": GatewayRpc(
        input={1: celaut_pb2.ShareLocationRequest, 2: celaut_pb2.Client},
        output={1: celaut_pb2.ShareLocation},
        auth="client",
    ),
    "IntroducePeer": GatewayRpc(
        input={1: celaut_pb2.Signed, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Ack},
        auth="client",
    ),
    "GenerateClient": GatewayRpc(
        input={1: celaut_pb2.Client, 2: celaut_pb2.Signed},
        output=GenerateClient_output_indices,
        auth="none",
    ),
    "AssociateClient": GatewayRpc(
        input={1: celaut_pb2.Signed, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Ack},
        auth="client",
    ),
    "GenerateDepositToken": GatewayRpc(
        input={1: celaut_pb2.Client},
        output={1: celaut_pb2.TokenMessage},
        auth="client",
    ),
    "Payable": GatewayRpc(
        input={1: celaut_pb2.Payment, 2: celaut_pb2.Client},
        output={1: buffer_pb2.Empty},
        auth="client",
    ),
    "ModifyServiceSystemResources": GatewayRpc(
        input={1: celaut_pb2.ModifyServiceSystemResourcesInput, 2: celaut_pb2.Client},
        output={1: celaut_pb2.InstanceState},
        auth="token+client",
    ),
    "GetServiceEstimatedCost": GatewayRpc(
        input=StartService_input_indices,
        output={1: celaut_pb2.Signed},
        auth="client",
    ),
    "GetResourceAvailability": GatewayRpc(
        input={1: celaut_pb2.ResourceAvailabilityRequest, 2: celaut_pb2.Client},
        output={1: celaut_pb2.ResourceAvailability},
        auth="client",
    ),
    "GetService": GatewayRpc(
        input={1: celaut_pb2.Hash, 2: celaut_pb2.Client},
        output={
            4: celaut_pb2.Hash,
            5: celaut_pb2.Service,
        },
        auth="client",
    ),
    "GetMetrics": GatewayRpc(
        input={1: celaut_pb2.TokenMessage},
        output={1: celaut_pb2.InstanceState},
        auth="token",
    ),
    "GetClientMetrics": GatewayRpc(
        input={1: celaut_pb2.Client},
        output={1: celaut_pb2.Amount},
        auth="client",
    ),
    "GetBalanceStatement": GatewayRpc(
        input={1: celaut_pb2.BalanceStatementRequest, 2: celaut_pb2.Client},
        output={1: celaut_pb2.Signed},
        auth="client",
    ),
    "ServiceTunnel": GatewayRpc(
        # Index 1 is TunnelRequest (token, optional instance_ref, port, policies). Index 3
        # is a TunnelAddress for a tunnel with no token, to a slot that declares tunnel_auth=address.
        input={1: celaut_pb2.TunnelRequest, 3: celaut_pb2.TunnelAddress, 0: bytes},
        # Index 2 only for a caller that asks for receipts in TunnelRequest.policies:
        # a Signed TunnelCheckpoint.
        output={0: bytes, 2: celaut_pb2.Signed},
        auth="token",
    ),
}


def _type_name(message_type) -> str:
    return "bytes" if message_type is bytes else message_type.DESCRIPTOR.full_name


def _objects(table: Dict[int, type]) -> str:
    return ", ".join(f"index {i} is {_type_name(t)}" for i, t in sorted(table.items()))


def rpc_line(method: str) -> str:
    """The value of the line ``rpc.<method>`` of the layer celaut-gateway.

    The line says, as facts, what the table above says: the type of the object at each
    bee-rpc index, in each direction, and the kind of authentication, which the line
    ``auth.<kind>`` of the layer defines. ``contract/scripts/gateway.py`` writes it, and
    ``src.identity.transport_stack.gateway_rpc_pairs`` gives it to the tests.
    """
    rpc = GATEWAY_RPCS[method]
    return (
        f"the client sends objects with these types: {_objects(rpc.input)}; "
        f"the server sends objects with these types: {_objects(rpc.output)}; "
        f"the authentication is auth.{rpc.auth}"
    )


def rpc_input(method: str) -> Dict[int, type]:
    """A fresh copy of ``method``'s request indices.

    A copy because bee_rpc writes into the dict it is handed (it adds ``0: bytes``),
    so passing the table itself would change it for every later call.
    """
    return dict(GATEWAY_RPCS[method].input)


def rpc_output(method: str) -> Dict[int, type]:
    """A fresh copy of ``method``'s response indices. See :func:`rpc_input`."""
    return dict(GATEWAY_RPCS[method].output)
