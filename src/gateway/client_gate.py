"""Requires a client_id before a Gateway RPC does anything else (issue #428).

Every RPC but ``GenerateClient`` used to be reachable by anyone who could open a gRPC
connection, with no identity and no cost -- ``IntroducePeer`` was the sharpest case
(a signed announcement is free to mint and still costs this node a DB write per call),
but the same shape applied to the rest: nothing distinguished one caller from another,
so nothing could be rate-limited.

The fix generalizes a mechanism this node already has in the other direction.
``get_client_id_on_other_peer`` (``src/manager/manager.py``) mints a ``client_id`` at a
peer before calling that peer's billable RPCs; this module is the inbound half of the
same idea. ``client_id`` -- not the caller's IP -- is the identity to key on: an IP is
free to rotate and tells this node little (NAT, shared egress, a busy hub dialled by
many operators), while a ``client_id`` is free only up to
``free_tier.MAX_WORK_FREE_CLIENTS_PER_DIFFICULTY`` and increasingly proof-of-work-gated
after (issue #361) -- exactly the property a Sybil-resistant identifier needs.

Two exemptions, and nothing else:

- A caller that is a locally-running instance of this node, identified by its address
  the same way ``ModifyServiceSystemResources`` already does
  (``get_internal_service_id_by_uri``). It isn't an external caller, so there is
  nothing here to rate-limit it against beyond what its own balance already prices.
- ``GenerateClient`` itself, which is how a caller gets a ``client_id`` in the first
  place and is therefore never gated by this module.

The ``Client`` is the first message of a request. :func:`read_caller` reads it and checks
it before the node reads the rest. Before the check passes, the node holds at most
``receive_limits.SMALL_MESSAGE_BYTES`` of a message in memory, and it writes nothing to
disk. The node saves no received object for a caller that is not identified.

Everything else needs a ``client_id`` this node already minted (its tag verifies,
``client_pow.verify_client_id``, issue #727), and is then subject to
the shared rate limiter below -- one sliding window per ``client_id``, across every
gated RPC together (not a separate budget per method: ``IntroducePeer`` and
``GetMetrics`` don't need independent bookkeeping to make the point).
"""
import concurrent.futures
import itertools
import threading
import time
from collections import OrderedDict, deque
from typing import Deque, Dict, Iterator, NamedTuple, Optional, Union

import grpc
from bee_rpc.control import StreamControl
from google.protobuf.message import Message

from protos import celaut_pb2
from protos.gateway_bee import GATEWAY_RPCS, rpc_input
from protos.succession_bee import SUCCESSION_RPCS
from src.database.sql_connection import SQLConnection
from src.gateway.client_pow import verify_client_id
from src.manager.manager import get_internal_service_id_by_uri
from src.utils import descriptor_file, logger as log, receive_limits
from src.utils.bee_client import BeeClient
from src.utils.config import ConfigManager
from src.utils.utils import get_only_the_ip_from_context

env_manager = ConfigManager()
sc = SQLConnection()

# Bounds how many distinct client_ids the sliding window remembers at once. Only an id
# with a valid tag reaches the window (``verify_client_id``, issue #727), so every id in
# it came from GenerateClient. A caller cannot dodge the window by discarding a client_id
# for a fresh one -- minting one is priced by issue #361 -- so this exists only to cap memory against however many
# distinct clients are legitimately active, the same way utils.is_open's cache is
# capped against however many addresses peers have announced.
_MAX_TRACKED_CLIENTS = 10_000


class ClientRequired(Exception):
    """No usable identity: no local instance, and no valid, unthrottled client_id."""


def _config_number(key: str, default: float) -> float:
    try:
        return float(env_manager.get(key, default))
    except (TypeError, ValueError):
        return default


def _window_seconds() -> float:
    return _config_number("communication.CLIENT_RATE_LIMIT_WINDOW_SECONDS", 60)


def _max_calls_per_window() -> int:
    return int(_config_number("communication.CLIENT_RATE_LIMIT_MAX_CALLS", 120))


def _quarantine_seconds() -> float:
    return _config_number("communication.CLIENT_RATE_LIMIT_QUARANTINE_SECONDS", 300)


def simple_rpc_timeout_seconds() -> float:
    """How long a "simple" RPC -- one whose whole request is a handful of small
    control messages, never a full service body -- may wait for its next expected
    message before this node gives up on it.

    Generous on purpose (60s default): there is no legitimate reason a caller that
    has already opened the stream takes anywhere near that long to finish sending
    messages this small, in whatever order it chose to put them in, over any real
    network. What it bounds is a server thread parked forever by a peer that opens
    the stream and then sends less than it declared (or never sends the rest) --
    genuinely unauthenticated at that point, since nothing here has learned a
    client_id yet, so there is nothing to rate-limit against and a timeout is the
    only defense.
    """
    return _config_number("communication.SIMPLE_RPC_TIMEOUT_SECONDS", 60)


class _ClientCallWindow:
    """One shared sliding window of recent calls, keyed by client_id.

    In-memory only, on purpose: the rate limiting itself must cost this node no I/O
    (identifying the caller first -- a client_id existence check, or the local-instance
    lookup -- is a separate, cheap indexed read, the same one ModifyServiceSystemResources
    already pays; this class starts after that). The gateway serves every RPC on its
    own thread from a shared pool, so the state below is guarded by a lock rather than
    assumed single-threaded.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: "OrderedDict[str, Deque[float]]" = OrderedDict()
        self._quarantined_until: "OrderedDict[str, float]" = OrderedDict()

    def allow(self, client_id: str) -> bool:
        now = time.monotonic()
        window = _window_seconds()
        with self._lock:
            until = self._quarantined_until.get(client_id)
            if until is not None:
                if now < until:
                    self._quarantined_until.move_to_end(client_id)
                    return False
                del self._quarantined_until[client_id]

            calls = self._calls.get(client_id)
            if calls is None:
                calls = deque()
                self._calls[client_id] = calls
            self._calls.move_to_end(client_id)

            cutoff = now - window
            while calls and calls[0] < cutoff:
                calls.popleft()

            if len(calls) >= _max_calls_per_window():
                del self._calls[client_id]
                self._quarantined_until[client_id] = now + _quarantine_seconds()
                self._quarantined_until.move_to_end(client_id)
                while len(self._quarantined_until) > _MAX_TRACKED_CLIENTS:
                    # Same eviction as _calls below: a client_id that has been
                    # quarantined longest without asking again is what goes, not
                    # necessarily the one whose quarantine expires soonest -- an
                    # attacker minting fresh ids to fill this up still pays for each
                    # one (issue #361), so eviction here is a memory cap, not a
                    # pardon.
                    self._quarantined_until.popitem(last=False)
                log.LOGGER(
                    f"Client {client_id} quarantined for {_quarantine_seconds():.0f}s: "
                    f"more than {_max_calls_per_window()} calls in {window:.0f}s."
                )
                return False

            calls.append(now)

            while len(self._calls) > _MAX_TRACKED_CLIENTS:
                # Oldest-inserted, not oldest-called: move_to_end above keeps a client
                # that is still calling at the recent end, so this evicts whichever
                # client_id has gone longest without a call of its own.
                self._calls.popitem(last=False)

            return True


_window = _ClientCallWindow()


def require_caller(context, client_id: str = "") -> str:
    """The identity an RPC may proceed under, or raise ``ClientRequired``.

    Returns the local instance's own token, or the caller's ``client_id`` -- either
    way, something the caller of this function can log or bill against.
    """
    caller_ip = get_only_the_ip_from_context(context_peer=context.peer())
    local_instance = get_internal_service_id_by_uri(uri=caller_ip)
    if local_instance:
        return local_instance

    # Order matters (issue #727), cheapest first:
    # 1. The tag: CPU only. An id that this node did not issue stops here, so it costs no
    #    DB read and takes no slot in the window.
    # 2. The window: every id that reaches it came from GenerateClient, so a flood of
    #    random ids cannot evict the state of a real client.
    # 3. The DB: the tag does not say that the client still exists.
    if not verify_client_id(client_id):
        raise ClientRequired(
            f"This RPC requires a client_id minted by GenerateClient first. Wrong or missing client_id: {client_id!r}"
        )

    if not _window.allow(client_id):
        raise ClientRequired(
            f"Client {client_id} is calling too fast and is temporarily quarantined."
        )

    if not sc.client_exists(client_id=client_id):
        raise ClientRequired(
            f"This RPC requires a client_id minted by GenerateClient first. Wrong or missing client_id: {client_id!r}"
        )

    return client_id


def deposit_account(caller: str, client_id: str = "") -> str:
    """The account id that a new deposit token pays into (#630): a ``client_id`` or the
    token of the calling instance.

    A client gets a token for its own ``client_id``, as before. A local instance gets a
    token for itself (it sends no ``client_id``, or its own token), so a service that
    earns money can recharge its own MU. The node still proves the payment on the ledger
    and each token works once, so an instance cannot credit itself without paying. An
    instance that names anything else but an existing client is refused.
    """
    if not sc.internal_instance_exists(id=caller):
        return client_id  # a client: require_caller already checked it
    if not client_id or client_id == caller:
        return caller
    if verify_client_id(client_id) and sc.client_exists(client_id=client_id):
        return client_id
    raise ClientRequired("A deposit token pays into a client or into the caller itself.")


def require_father(caller: "Caller", token: str) -> None:
    """Refuse a call on the instance ``token`` unless its father is the caller, when the
    father is a client (issue #597).

    ``StopService`` and ``ModifyDeposit`` end or move the money of an instance. While the
    father is a client, that client is who may ask: the token alone is no longer enough,
    and the ``client_id`` sent has to be the father's, not merely a valid one -- a client
    holding another client's token must not stop its instance. :func:`read_caller`
    identified the caller, and that call paid the shared rate limit.

    A node that delegated the child here is a client: it minted a ``client_id`` on this
    node first (``get_client_id_on_other_peer``) and started the child with it, so this
    check applies to it.

    When the father is not a client -- another instance of this node -- no ``client_id``
    stands behind the instance, the token is the only credential this node can check,
    and the call passes. So does a token this node does not know: the call itself answers
    that.

    ``token`` is the id the father holds: a local instance's token, or the alias of a
    delegated one (``SQLConnection.father_of``).
    """
    father_id = sc.father_of(token)
    if not father_id or not verify_client_id(father_id) or not sc.client_exists(client_id=father_id):
        return
    if caller.refusal is not None:
        raise caller.refusal
    if caller.id != father_id:
        raise ClientRequired(
            "The father of this instance is a client, and this call must come from it."
        )


class Caller(NamedTuple):
    """Who sent a request, as :func:`read_caller` found it before it read the rest."""
    # The local instance at the address of the caller, or its client_id. "": not identified.
    id: str
    # The client_id of the Client of the request. "": the request has no Client.
    client_id: str = ""
    # Why the caller is not identified. Only for a method that accepts such a caller.
    refusal: Optional[ClientRequired] = None


def _auth_and_client_index(method: str) -> "tuple[str, int]":
    """The kind of authentication of ``method`` and the request index of its ``Client``."""
    rpc = GATEWAY_RPCS.get(method) or SUCCESSION_RPCS[method]
    index = next(i for i, t in rpc.input.items() if t is celaut_pb2.Client)
    return rpc.auth, index


def _one_message(first, request_iterator):
    """The buffers of the message that starts at ``first``, and no buffer after it.

    A ``Client`` has no bee-rpc blocks. A block marker would make the parser read a block of
    this node, or keep the marker, so it is refused."""
    for buffer in itertools.chain([first], request_iterator):
        if buffer.HasField("block"):
            raise ClientRequired("A Client has no blocks.")
        yield buffer
        # The end of a message, as bee-rpc finds it.
        if buffer.separator or not (buffer.HasField("chunk") or buffer.HasField("head")):
            return


def _take_client(request_iterator, index: int, timeout: float) -> "tuple[str, Iterator]":
    """The ``client_id`` of the first message of the request, if that message is at
    ``index``, the index of the ``Client``. And the rest of the request.

    Of any other first message this reads one buffer of the stream, and puts it back."""
    buffers = iter(request_iterator)

    def read():
        first = next(buffers, None)
        if first is None:
            yield "", buffers
            return
        # A buffer with no head is at index 1 (bee-rpc).
        if (first.head.index if first.HasField("head") else 1) != index:
            yield "", itertools.chain([first], buffers)
            return
        client = next(BeeClient.parse(
            _one_message(first, buffers),
            # Index 1 too: bee-rpc reads it when a message is empty.
            indices={1: celaut_pb2.Client, index: celaut_pb2.Client},
            max_inline_size=receive_limits.SMALL_MESSAGE_BYTES,
        ), None)
        yield (client.client_id if client else ""), buffers

    return next(BeeClient._bounded(read(), timeout))


def read_caller(request_iterator, context, method: str,
                timeout: Optional[float] = None) -> "tuple[Caller, Iterator]":
    """Identify the caller of ``method`` before the node reads the rest of the request.

    The first message of the request must be the ``Client``. A local instance is identified
    by its address and needs none. The result is the caller and the rest of the request.
    The call counts one time against the rate limit of the client, here.

    For a method with the authentication ``client``, a caller that is not identified raises
    ``ClientRequired``. For ``token+client``, the token in the payload can be the credential:
    the caller is returned with its ``refusal``, and the reader of the payload gives it the
    small limit (:func:`payload_limit`).
    """
    auth, index = _auth_and_client_index(method)
    if timeout is None:
        timeout = simple_rpc_timeout_seconds()
    client_id, rest = _take_client(request_iterator, index, timeout)
    try:
        return Caller(require_caller(context, client_id), client_id), rest
    except ClientRequired as e:
        refusal = ClientRequired(f"{e} The Client is the first message of the request.")
        if auth != "token+client":
            raise refusal from None
        return Caller("", client_id, refusal), rest


def payload_limit(method: str, caller: Caller) -> Optional[int]:
    """``max_inline_size`` of the messages after the ``Client`` of a ``method`` request."""
    if not caller.id:
        return receive_limits.SMALL_MESSAGE_BYTES
    return receive_limits.request_inline_bytes(method)


def refuse_late_client(message) -> None:
    """A request has one ``Client``, and it is the first message."""
    if isinstance(message, celaut_pb2.Client):
        raise ClientRequired("The Client is the first message of the request, and it is there one time.")


# What ``next_message_skipping`` returns when the request ends, and when its time is over.
END = object()
LATE = object()


def require_valid_bibliography(context, message) -> None:
    """Abort the call with ``INVALID_ARGUMENT`` if ``message`` breaks a rule of its
    bibliography (``descriptor_file.validate``). A handler calls this before it reads a
    descriptor of ``message``."""
    try:
        descriptor_file.validate(message)
    except ValueError as e:
        reason = f"The bibliography of the {type(message).__name__} is not valid: {e}."
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, reason)
        raise ValueError(reason) from None


def _payload_type(method: str) -> type:
    """The type of the payload of ``method``, which takes one payload message and one
    ``Client`` (``protos.gateway_bee.GATEWAY_RPCS``)."""
    indices = (GATEWAY_RPCS.get(method) or SUCCESSION_RPCS[method]).input
    payload_types = [t for t in indices.values() if t is not celaut_pb2.Client]
    if len(indices) != 2 or len(payload_types) != 1:
        raise ValueError(
            f"{method} does not take one payload and one Client "
            "(protos.gateway_bee.GATEWAY_RPCS)."
        )
    return payload_types[0]


def parse_with_client(
        request_iterator,
        context,
        method: str,
        timeout: Optional[float] = None,
) -> "tuple[Optional[Message], Caller]":
    """Parse a ``method`` request: the ``Client``, and then the payload.

    The method must take one payload message and one ``Client``. The result is
    ``(payload_or_None, caller)``. The ``Client`` is checked first (:func:`read_caller`).
    For a caller that is not identified, this reads one message of at most
    ``receive_limits.SMALL_MESSAGE_BYTES``. ``timeout`` defaults to
    ``simple_rpc_timeout_seconds()``: it bounds the wait for each next message.
    """
    payload_type = _payload_type(method)
    if timeout is None:
        timeout = simple_rpc_timeout_seconds()
    caller, rest = read_caller(request_iterator, context, method, timeout=timeout)
    payload = None
    for r in BeeClient.parse(
            rest,
            indices=rpc_input(method),
            timeout=timeout,
            max_inline_size=payload_limit(method, caller),
    ):
        refuse_late_client(r)
        if isinstance(r, payload_type):
            payload = r
        if not caller.id:
            break
    return payload, caller


def parse_with_client_skipping(
        request_iterator,
        context,
        method: str,
        timeout: Optional[float] = None,
        control: Optional[StreamControl] = None,
):
    """Like ``parse_with_client``, for a payload that holds bee-rpc blocks. Use it with
    ``yield from`` in a handler.

    The generator yields skip requests (``StreamControl``, bee-rpc) in the response
    direction while it reads. A sender that uses ``block_skip`` stops the body of each
    block that this node holds, so the node does not receive it. Any other sender
    ignores the requests and sends each block in full.

    It stops reading when it holds the payload. It does not wait for the end of the
    request, because a sender with ``block_skip`` keeps the request open until the
    response ends. If the request ends first, it returns what it has. The value of the
    generator is ``(payload_or_None, caller)``.

    ``timeout`` (default ``simple_rpc_timeout_seconds()``) bounds the wait for each next
    message, as in ``parse_with_client``. A reader that waits longer raises
    ``TimeoutError``.

    Give ``control`` if the answer holds blocks too. Then call ``control.watch()`` and give
    it to ``BeeClient.respond``, so that the node does not send the blocks that the caller
    holds.
    """
    payload_type = _payload_type(method)
    caller, rest = read_caller(request_iterator, context, method, timeout=timeout)
    state = {"payload": None}

    def handle(message):
        refuse_late_client(message)
        if isinstance(message, payload_type):
            state["payload"] = message
        return None if state["payload"] is None and caller.id else 0.0

    yield from read_request_skipping(
        rest, rpc_input(method), control or StreamControl(), handle, timeout=timeout,
        max_inline_size=payload_limit(method, caller))
    return state["payload"], caller


def next_message_skipping(executor, parser, control: StreamControl,
                          timeout: Optional[float] = None):
    """Read the next message of ``parser`` on a thread of ``executor``. Use it with
    ``yield from`` in a handler.

    The generator yields each skip request of ``control`` when it is queued, also while the
    parser reads: the sender goes on with the body of the block until the request arrives.
    The value of the generator is the message, ``END`` if the request ended, or ``LATE`` if
    the message did not come in ``timeout`` seconds (``None``: no limit). An error of the
    parser is raised here.
    """
    deadline = None if timeout is None else time.monotonic() + timeout
    future = executor.submit(next, parser, END)
    future.add_done_callback(lambda _: control.wake())
    while not future.done():
        left = None if deadline is None else deadline - time.monotonic()
        if left is not None and left <= 0:
            return LATE
        # It returns for a request, for the end of the future or for the deadline.
        request = control.next_outbound(left)
        if request is not None:
            yield request
    message = future.result()
    # A skip that the last message queued goes before the next answer.
    yield from control.pending_outbound()
    return message


def read_request_skipping(
        request_iterator,
        indices,
        control: StreamControl,
        handle,
        timeout: Optional[float] = None,
        partitions_message_mode: Union[bool, Dict[int, bool]] = True,
        max_dir_size: Optional[int] = None,
        max_inline_size: Optional[int] = None,
):
    """Read a request on a worker thread. Use it with ``yield from`` in a handler.

    The generator yields the skip requests of ``control`` in the response direction while it
    reads (see ``parse_with_client_skipping``). It does not wait for the end of the request.

    ``handle(message)`` gets each message. It returns ``None`` to keep reading. It returns a
    number of seconds when the handler holds what it needs: the reader then waits at most
    that long for one more message and calls ``handle`` again if one comes. ``0.0`` stops at
    once. If the request ends, the reader stops. ``partitions_message_mode`` is the one of
    ``BeeClient.parse``: one value for every index, or a dict with one for each index (as
    ``StartService_input_message_mode``). An index in mode ``False`` comes as a ``Dir`` when its
    message holds blocks (``descriptor_blocks.read_message`` reads it): bee-rpc does not rebuild
    a block that sits inside a field of a message in the other mode. ``timeout`` (default
    ``simple_rpc_timeout_seconds()``) bounds the wait for each next message. A reader that
    waits longer raises ``TimeoutError``. ``max_dir_size`` and
    ``max_inline_size`` are the ones of ``BeeClient.parse``.
    """
    if timeout is None:
        timeout = simple_rpc_timeout_seconds()
    parser = BeeClient.parse(request_iterator, indices=indices, control=control,
                             partitions_message_mode=partitions_message_mode,
                             max_dir_size=max_dir_size, max_inline_size=max_inline_size)
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    wait = timeout
    try:
        while True:
            message = yield from next_message_skipping(executor, parser, control, wait)
            if message is LATE:
                if wait < timeout:
                    # The grace time is over: the handler has what it needs.
                    return
                raise TimeoutError(f"No message received within {timeout}s.")
            if message is END:
                return
            more = handle(message)
            if more is None:
                wait = timeout
            elif more <= 0:
                return
            else:
                wait = more
    finally:
        # A reader that waits on the socket ends when the call ends.
        executor.shutdown(wait=False)
