"""The most bytes of one received message, for each RPC.

bee-rpc has two limits. ``max_inline_size`` is for a message that the node parses in memory.
``max_dir_size`` is for a message that the node writes to disk (Dir mode). bee-rpc applies
each one while the pieces arrive, so the node does not hold or write more than the limit
(plus one piece of the stream).

In memory there are two limits:

- A direction of an RPC whose types cannot carry a document (no ``Descriptor`` and no
  ``Signed``) has ``SMALL_MESSAGE_BYTES``. This is so for the requests of
  ``_SMALL_REQUESTS`` and the answers of ``_SMALL_ANSWERS``.
- All other directions can carry a bibliography, and a signed announcement has some hundred
  MB. They keep the limit of bee-rpc (``Enviroment.max_inline_size``, 256 MiB).

In Dir mode, each such receive from a peer or a client has a limit of its own. It is not a
global limit (``modify_env``), because a local ``import`` and a local pack also write in Dir
mode.

A limit is for one message. A stream of messages has no limit here: its reader bounds the
count of the messages where it has a setting for it.

``Chat`` and ``Observe`` are typed gRPC services: the limit of gRPC (4 MiB) applies to them.
"""
from typing import Optional

from src.utils.config import ConfigManager
from src.utils.config_validation import (
    DEFAULT_MAX_SERVICE_RECEIVE_SIZE, SERVICE_RECEIVE_SIZE_KEY, config_count)

# A message that holds only identifiers, tokens, amounts, hashes and a short text.
SMALL_MESSAGE_BYTES = 64 * 1024
# The second message of GenerateClient, the binding: a Signed Client with the documents of
# its signature. The node reads it from a client that it just made, which can be free. The
# binding that this node sends has about 276 kB.
BINDING_MESSAGE_BYTES = 1024 * 1024
# The first message of a ServiceTunnel, which the node reads before it checks the token.
# A TunnelRequest with the setting remaining-hops has the documents of that setting, about
# 2.5 MB.
TUNNEL_HANDSHAKE_BYTES = 4 * 1024 * 1024

# The RPCs of the Gateway and of Successions (``Get``, ``Push``), by name.
_SMALL_REQUESTS = frozenset({
    "StopService", "ModifyDeposit", "GetPeerInfo", "ListPeers", "GetReputationProofs",
    "GetObject", "GenerateDepositToken", "GetService", "GetMetrics", "GetClientMetrics",
    "Get",
})
# The answer of GetService is here for its Hash only: the node gets its Service in Dir
# mode, which has the limit ``service_bytes``.
_SMALL_ANSWERS = frozenset({
    "StopService", "ModifyDeposit", "PushReputationProof", "LocateShare", "IntroducePeer",
    "AssociateClient", "GenerateDepositToken", "Payable", "GetService", "GetClientMetrics",
    "Push",
})


def request_inline_bytes(rpc: str) -> Optional[int]:
    """``max_inline_size`` of the request of ``rpc``. None: the limit of bee-rpc."""
    return SMALL_MESSAGE_BYTES if rpc in _SMALL_REQUESTS else None


def answer_inline_bytes(rpc: str) -> Optional[int]:
    """``max_inline_size`` of the answer of ``rpc``. None: the limit of bee-rpc."""
    return SMALL_MESSAGE_BYTES if rpc in _SMALL_ANSWERS else None


# The information of a peer (GetPeerInfo, ListPeers) and a succession (Get, Push).
PEER_MESSAGE_BYTES = 256 * 1024 * 1024


def service_bytes() -> int:
    """``main.MAX_SERVICE_RECEIVE_SIZE``: a service of a StartService or
    GetServiceEstimatedCost request, or of a GetService answer."""
    limit = config_count(ConfigManager().get("main.MAX_SERVICE_RECEIVE_SIZE"),
                         SERVICE_RECEIVE_SIZE_KEY, minimum=1)
    return DEFAULT_MAX_SERVICE_RECEIVE_SIZE if limit is None else limit
