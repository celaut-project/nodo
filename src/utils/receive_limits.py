"""The most bytes that one receive of a remote message writes to disk (bee-rpc ``max_dir_size``).

A node gets some messages in Dir mode: it writes them to disk, with no limit of memory. Each
such receive from a peer or a client has a limit of its own. It is not a global limit
(``modify_env``), because a local ``import`` and a local pack also write in Dir mode.

A limit is for one message. A stream of messages has no limit here: its reader bounds the
count of the messages where it has a setting for it.
"""
from src.utils.config import ConfigManager
from src.utils.config_validation import (
    DEFAULT_MAX_SERVICE_RECEIVE_SIZE, SERVICE_RECEIVE_SIZE_KEY, config_count)

# The information of a peer (GetPeerInfo, ListPeers) and a succession (Get, Push).
PEER_MESSAGE_BYTES = 256 * 1024 * 1024


def service_bytes() -> int:
    """``main.MAX_SERVICE_RECEIVE_SIZE``: a service of a StartService or
    GetServiceEstimatedCost request, or of a GetService answer."""
    limit = config_count(ConfigManager().get("main.MAX_SERVICE_RECEIVE_SIZE"),
                         SERVICE_RECEIVE_SIZE_KEY, minimum=1)
    return DEFAULT_MAX_SERVICE_RECEIVE_SIZE if limit is None else limit
