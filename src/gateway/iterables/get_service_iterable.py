from typing import Generator
from bee_rpc.utils import get_expanded_block_length

from protos import celaut_pb2
from protos.gateway_bee import rpc_input, rpc_output
from src.gateway.client_gate import read_caller, refuse_late_client, simple_rpc_timeout_seconds
from src.gateway.iterables.abstract_input_service_iterable import find_service_hash
from src.virtualizers.architecture import UnsupportedArchitectureException
from src.utils import receive_limits
from src.utils.bee_client import BeeClient, Buffer, StreamControl
from src.utils.logger import LOGGER as logger
from src.utils.partial_service import is_partial
from src.utils.utils import service_extended, read_metadata_from_disk


class GetServiceIterable:

    def __init__(self, request_iterator, context):
        # Shared with the response's serialize_to_buffer below: the parse side
        # queues a skip request the moment it meets the start of a block we
        # already hold, and the serialize side is what actually stops sending
        # one -- see bee_rpc.control.StreamControl and issue #371.
        self.control = StreamControl()
        self.request_iterator = request_iterator
        self.context = context

    def __iter__(self) -> Generator[Buffer, None, None]:
        logger('Request for a service.')
        service_hash = None
        # The Client is checked first. Then the node reads Hash messages until one of
        # them has the type of its registry.
        _, request = read_caller(self.request_iterator, self.context, "GetService")
        # Bounded: the request direction is never drained by this iterable (block-skip
        # keeps it open afterwards for the peer's later skip requests, control.watch()
        # below), so waiting on a message with no upper bound would block a server thread
        # forever the moment a caller sends less than it declared.
        parser = BeeClient.parse(
            request,
            indices=rpc_input("GetService"),
            control=self.control,
            timeout=simple_rpc_timeout_seconds(),
            max_inline_size=receive_limits.request_inline_bytes("GetService"),
        )
        try:
            for r in parser:
                refuse_late_client(r)
                if type(r) is celaut_pb2.Hash:
                    service_hash, _ = find_service_hash(r)
                else:
                    logger(f'The hash provided has wrong type. {type(r)}')
                    continue
                if service_hash:
                    break
        except TimeoutError as e:
            logger(f"Gave up waiting for the rest of a GetService request: {e}")

        if not service_hash:
            logger("Any service hash on the request input.")
            return

        # A partial service has no filesystem: what this node would send is not the
        # service. The peer gets the same answer as for a service that this node lacks.
        if is_partial(service_hash):
            logger(f"The service {service_hash} is partial on this node, so it is not sent.")
            return

        # Our side of the request is fully parsed, but the peer's skip requests
        # -- naming blocks it already holds -- only start arriving once it
        # begins parsing what we are about to send below. Keep reading the
        # request direction in the background for exactly those, the way
        # StreamControl.watch() is meant to be used from a server handler.
        self.control.watch()

        try:
            yield from BeeClient.respond(
                message_iterator=service_extended(
                    metadata=read_metadata_from_disk(service_hash=service_hash),
                    recursion_guard_token=None  # TODO: Needed if executing the same RPC to peers as well, in case the service is not available locally.
                ),
                indices=rpc_output("GetService"),
                control=self.control,
            )
        except UnsupportedArchitectureException as e:
            raise e
        finally:
            # `_skip` is what the peer asked us to skip: blocks it already held,
            # so their bodies never left this node. Reported here because
            # dedup that saves nothing visible is dedup an operator has no way
            # to notice is (or isn't) working.
            # A copy: a request can still arrive on the thread of ``watch``.
            skipped = set(self.control._skip)
            if skipped:
                saved = sum(get_expanded_block_length(block_id) for block_id in skipped)
                logger(
                    f"Skipped {len(skipped)} block(s) already held by the peer "
                    f"({saved} bytes)."
                )
            logger("Finalized request for a service.")
