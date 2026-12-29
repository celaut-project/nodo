"""GetObject: one object that this node publishes, by its digest (#849).

The node serves only what it publishes for others to read: now, the ``Signed`` of each
claim that it published on a ledger (``claim_publication.published``). It never reads a
file that the caller names.
"""
import os
import shutil

import grpc

from protos.gateway_bee import rpc_output
from src.gateway.client_gate import ClientRequired, parse_with_client
from src.reputation_system import claim_publication, offchain_limits
from src.utils.bee_client import BeeClient


class GetObjectIterable:
    def __init__(self, request_iterator, context):
        self.request_iterator = request_iterator
        self.context = context

    def __iter__(self):
        wanted, identified = parse_with_client(self.request_iterator, self.context, method="GetObject")
        caller = identified.id
        try:
            max_bytes = offchain_limits.admit_object(caller)
        except offchain_limits.Refused as e:
            raise ClientRequired(str(e))
        data = None if wanted is None else claim_publication.published(wanted)
        if data is None:
            self.context.abort(grpc.StatusCode.NOT_FOUND,
                               "This node does not publish an object with that digest.")
        try:
            size = os.path.getsize(data.dir)
            if size > max_bytes:
                self.context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED,
                                   "Over the bytes that this client may take for now.")
            offchain_limits.charge_pull(caller, size)
            yield from BeeClient.respond([data], indices=rpc_output("GetObject"))
        finally:
            shutil.rmtree(os.path.dirname(data.dir), ignore_errors=True)
