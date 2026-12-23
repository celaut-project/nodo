from typing import Generator

from protos import celaut_pb2
from src.gateway.client_gate import (
    parse_with_client_skipping, require_caller, require_valid_bibliography,
)
from src.utils import activity_window, descriptor_file
from src.utils.bee_client import BeeClient, Buffer
from src.utils.cost_functions.architecture_resources import (
    NOT_EXECUTING_REASON, executes_locally, question_of_container,
)
from src.utils.cost_functions.resource_availability import get_architecture_availability
from src.utils.logger import LOGGER as logger
from src.utils.quantities import QuantityError
from src.utils.tools.query_cache import QueryCache, availability_ttl, canonical_key


def _answer(availability: dict, opens_at: int) -> celaut_pb2.ResourceAvailability:
    """The message for ``availability``. Its ``unknown_formals``, if any, are in catalog form."""
    answer = celaut_pb2.ResourceAvailability(
        can_execute=availability["can_execute"],
        reason=availability.get("reason", ""),
        opens_at=opens_at,
        unknown_formals=availability.get("unknown_formals", ()),
    )
    if len(answer.unknown_formals):
        answer.bibliography.extend(descriptor_file.message_bibliography([answer]))
    return answer


class GetResourceAvailabilityIterable:
    """Answers "could you run an instance of this architecture, shaped like this, right now?".

    Unlike GetServiceEstimatedCost, the input holds a Service.Container, complete or
    partial, that need not be the container of any packed service on either side -- there is no hash to look up and
    no registry round-trip. It is what a peer evaluating the Service.Workload entries
    of a service asks, since a descendant workload may declare only resources (a
    partial `service`), with no `hash` or complete `service`.

    The answer is `get_architecture_availability`'s, verbatim: the same admission gate a
    real StartService goes through locally, so a peer is told exactly what this node
    would decide about itself and nothing more.

    The answer depends only on the question, so it is remembered by the content of the
    question for `network.QUERY_CACHE_AVAILABILITY_TTL_SECONDS` (#456), and one asked
    while it is being computed waits for that answer. Availability moves fast, which is
    why that TTL is short, and every local start, stop or resize forgets these answers
    at once; 0 turns the cache off. See `src/utils/tools/query_cache.py`.
    """

    def __init__(self, request_iterator, context):
        self.request_iterator = request_iterator
        self.context = context

    def __iter__(self) -> Generator[Buffer, None, None]:
        logger('Request for resource availability.')
        try:
            # An empty request is a well-formed question with a trivial answer ("can
            # you run something with no declared limits?"), so it is answered rather
            # than refused -- the same shape get_resource_availability itself gives an
            # unset `at_most`.
            #
            # The documents of the descriptors are blocks. The reader asks the sender to
            # skip the blocks that this node holds.
            request, client_id = yield from parse_with_client_skipping(
                self.request_iterator, method="GetResourceAvailability"
            )
            require_caller(self.context, client_id)
            request = request or celaut_pb2.ResourceAvailabilityRequest()
            require_valid_bibliography(self.context, request)
            # Devices (#536) are not attached by this node yet: a request that asks for
            # one is a no with the reason, never an answer about the main resources only.
            devices_asked = len(request.container.devices) > 0
            # The container gives the question: its architecture and its resources. A
            # formal that is not valid is a no with the reason.
            try:
                question = question_of_container(request.container, request.bibliography)
                not_valid = ""
            except QuantityError as e:
                question, not_valid = celaut_pb2.ArchitectureResources(), str(e)

            # A node that runs nothing itself has no room to report. `get_architecture_
            # availability` answers for this machine, and saying "yes" would get a
            # workload sent here that `launch_service` has no local candidate to run:
            # the answer is no, and the machine is not measured at all. Ahead of the
            # cache, so a remembered "yes" from before the key was turned off is never
            # served, and the hours need no overlay: the reason is not about them.
            if not executes_locally():
                availability = {"can_execute": False, "reason": NOT_EXECUTING_REASON}
            elif not_valid:
                availability = {"can_execute": False, "reason": not_valid}
            elif devices_asked:
                availability = {
                    "can_execute": False,
                    "reason": "This node does not attach devices.",
                }
            else:
                availability = QueryCache().get_or_compute(
                    canonical_key("GetResourceAvailability", question),
                    availability_ttl(),
                    lambda: get_architecture_availability(question),
                )

            # After the cache, so the hours always win over a remembered answer.
            #
            # Outside `activity_window` the answer is no, whatever the resources say.
            # A peer probing this node's capacity is asking whether it could place a
            # workload here, and after hours it could not -- reporting the room this
            # machine has would get the workload sent and then refused at launch.
            #
            # Overlaid here rather than inside `get_resource_availability` because that
            # function answers "does this shape fit?", which is a question about the
            # machine, and is also what the operator's own launches go through. The
            # hours belong to the door, not to the room.
            # `opens_at` (#344) is set only for this cause: the unix time of the next opening.
            opens_at = 0
            if executes_locally() and not activity_window.is_open():
                availability = dict(
                    availability,
                    can_execute=False,
                    reason=activity_window.closed_reason(),
                )
                opens_at = activity_window.next_open()

            # No `indices`: the response is a single flat message, the same shape
            # StopService's Refund is serialized with. The caller pairs it with
            # `indices_parser=ResourceAvailability` + `partitions_message_mode_parser`.
            yield from BeeClient.respond(
                message_iterator=_answer(availability, opens_at)
            )
        finally:
            logger('End request for resource availability.')
