"""Bounded peer gossip, behind the same caller gate as GetPeerInfo."""
from protos.gateway_bee import rpc_output
from src.database.sql_connection import SQLConnection
from src.gateway.client_gate import read_caller
from src.utils.bee_client import BeeClient, StreamControl
from src.utils.config import ConfigManager
from src.utils.peer_gossip import gossip_limit, iter_gossip_peers


class ListPeersIterable:
    def __init__(self, request_iterator, context):
        self.request_iterator = request_iterator
        self.context = context

    def _peers(self):
        config = ConfigManager()
        if not config.get("communication.SHARE_KNOWN_PEERS", True):
            return
        limit = gossip_limit(config, "MAX_PEERS_PER_GOSSIP_RESPONSE", 100)
        for peer in iter_gossip_peers(SQLConnection(), limit):
            if not self.context.is_active():
                return
            yield peer

    def __iter__(self):
        # The peers hold their documents as blocks. The control carries the blocks that the
        # caller holds, so this node does not send them again (issue #371).
        control = StreamControl()
        _, request = read_caller(self.request_iterator, self.context, "ListPeers")
        control.watch(request)
        yield from BeeClient.respond(self._peers(), indices=rpc_output("ListPeers"), control=control)
