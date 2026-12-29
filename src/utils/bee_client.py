"""Every gRPC-framing call this node makes through bee_rpc, in one place.

bee_rpc is the wire format every Gateway RPC actually speaks: each one is declared as
``stream buffer.Buffer -> stream buffer.Buffer`` in celaut.proto, and bee_rpc is what
turns that raw byte stream into the typed messages (``Peer``, ``Client``, ...) the
rest of this codebase works with.

Two layers:

- The **named, per-RPC methods** (``introduce_peer``, ``start_service``, ...) are what
  every outbound caller should reach for. Each one already knows that RPC's own wire
  shape -- which stub method, which envelope, which response type -- so a call site
  needs nothing but the channel and the Python values that RPC actually cares about, no
  ``celaut_pb2_grpc``/indices boilerplate repeated at every call site that happens to
  ask a peer the same question.
- The **generic primitives** (``parse``/``parse_one``/``respond``/``call``/``call_one``)
  are what those methods are built from, and what a *server* handler (a gateway.py
  method, an iterable) still uses directly -- an inbound request's own shape is
  intrinsic to the handler answering it, not something reused across call sites the way
  an outbound RPC is.

Not included: ``bee_rpc``'s content-addressed block storage/packing API
(``block_builder``, ``Dir`` as a *packing* concept, ``Enviroment``/``modify_env``,
hashing helpers). That is a different concern -- reading and writing packed service
blobs on disk -- from framing a gRPC call, and the files that do it keep importing
``bee_rpc`` directly.
"""
from __future__ import annotations
import concurrent.futures
import itertools
import itertools
from typing import Any, Optional, Sequence, Union, TYPE_CHECKING

from bee_rpc import client as bee
from bee_rpc import buffer_pb2
from bee_rpc.control import StreamControl

from protos import celaut_pb2
from protos import chat_pb2, celaut_pb2_grpc, succession_pb2, succession_pb2_grpc
from protos import succession_bee
from src.utils import succession_wire
from src.utils import descriptor_blocks, receive_limits, received_signed
from protos.gateway_bee import (
    GetService_output_message_mode,
    rpc_input,
    rpc_output,
)

if TYPE_CHECKING:
    from src.utils.shared_filesystems import NetworkShare

# Re-exported so a caller that only talks to BeeClient never needs a second import
# for the couple of bee_rpc names that are types/utilities rather than calls.
Buffer = buffer_pb2.Buffer
Dir = bee.Dir


def _with_client(message, client_id: str):
    """``message`` as the input of a request: the ``Client`` first when there is a
    ``client_id``, ``message`` alone when there is none. The node that gets the request
    reads and checks the ``Client`` before the rest (``client_gate.read_caller``)."""
    if not client_id:
        return message
    return [celaut_pb2.Client(client_id=client_id), message]


class BeeClient:
    """Stateless: every method is a thin wrapper around one bee_rpc shape."""

    # ------------------------------------------------------------------
    # Generic primitives. Server handlers use these directly; the named
    # methods below are built out of ``call``/``call_one``.
    # ------------------------------------------------------------------

    @staticmethod
    def parse(
            request_iterator, indices, partitions_message_mode: Any = True,
            control: Optional[StreamControl] = None, timeout: Optional[float] = None,
            max_dir_size: Optional[int] = None,
            max_inline_size: Optional[int] = None,
    ):
        """The raw, possibly-multi-message parse -- iterate this (``for r in ...``)
        when a request's envelope can carry more than one kind of message (a
        pattern-matching loop over the result), or when its response needs
        block-skip (``control``, issue #371).

        ``timeout``, when given, bounds how long any single next message may take to
        arrive -- not the call as a whole -- so a handler whose whole request is a
        short, fixed set of small control messages (a client_id, a hash, a resource
        profile, ...) cannot be held open forever by a peer that opens the stream and
        sends less than it declared, or sends it out of the order this parse happens
        to look for first. Leave it unset for a handler that legitimately keeps
        reading past its own parsing (``control``'s later ``watch()`` phase during a
        large response, ``ServiceTunnel``'s relay) -- there, a quiet stretch is normal,
        not an attack.

        ``max_dir_size`` is the most bytes that one message in Dir mode writes to disk
        (``receive_limits``). ``max_inline_size`` is the same for a message that is parsed in
        memory (None: the limit of bee-rpc). A larger one raises ``MessageTooLarge``.
        """
        generator = bee.parse_from_buffer(
            request_iterator=request_iterator,
            indices=indices,
            partitions_message_mode=partitions_message_mode,
            control=control,
            max_dir_size=max_dir_size,
            max_inline_size=max_inline_size,
        )
        return BeeClient._bounded(generator, timeout) if timeout else generator

    @staticmethod
    def read_first_message(request_iterator, indices, accepted, max_inline_size: int, timeout: float,
                           blocks: bool = False):
        """The first message of a request, parsed with its own limit, and the rest of the
        stream: ``(message_or_None, rest)``. Parse ``rest`` with a second call.

        It reads the first message only if its bee-rpc index is in ``accepted``. Of any
        other message it reads one buffer, puts it back, and gives None. The message stays
        in memory, at most ``max_inline_size`` bytes. It reads no buffer after the message,
        also when the message is empty (the value is then None).

        With ``blocks`` False, a message with a block raises ``ValueError``: a block can
        make the parser read a block of this node. ``indices`` needs the index 1.
        """
        buffers = iter(request_iterator)

        def one_message(first):
            for buffer in itertools.chain([first], buffers):
                if not blocks and buffer.HasField("block"):
                    raise ValueError("The first message of a request has no blocks.")
                yield buffer
                # The end of a message, as bee-rpc finds it.
                if buffer.separator or not any(map(buffer.HasField, ("chunk", "head", "block"))):
                    return

        def read():
            first = next(buffers, None)
            if first is None:
                yield None, buffers
                return
            # A buffer with no head is at index 1 (bee-rpc).
            if (first.head.index if first.HasField("head") else 1) not in accepted:
                yield None, itertools.chain([first], buffers)
                return
            message = one_message(first)
            value = next(BeeClient.parse(
                message, indices=dict(indices), max_inline_size=max_inline_size,
            ), None)
            # The parser stops at the end of a block, before the separator of the message.
            for _ in message:
                pass
            yield value, buffers

        return next(BeeClient._bounded(read(), timeout))

    @staticmethod
    def parse_one(
            request_iterator, indices, partitions_message_mode: Any = True, default=None,
            timeout: Optional[float] = None, control: Optional[StreamControl] = None,
            max_inline_size: Optional[int] = None,
    ):
        """The common case: exactly one message is expected out of the request, or
        ``default`` when the caller sent nothing (or the wrong type). ``control`` is the
        one that the response uses (``respond``): the request direction then carries the
        blocks that the caller already holds."""
        return next(
            BeeClient.parse(request_iterator, indices, partitions_message_mode,
                            control=control, timeout=timeout,
                            max_inline_size=max_inline_size),
            default,
        )

    _NOTHING = object()

    @staticmethod
    def _bounded(iterator, timeout: float):
        """Wrap ``iterator`` so each ``next()`` gives up after ``timeout`` seconds.

        Every pull is run on a dedicated one-off worker thread, because nothing short
        of that can interrupt a call blocked on socket I/O -- gRPC's Python request
        iterators have no cooperative-cancellation hook to poll instead. Past a
        timeout the worker is simply abandoned (``shutdown(wait=False)``): it is not
        killed, but it is never asked for another item either, and it ends on its own
        the moment the underlying gRPC call is torn down -- which raising here, and
        the caller refusing the RPC in response, is exactly what triggers.
        """
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            while True:
                future = executor.submit(next, iterator, BeeClient._NOTHING)
                try:
                    item = future.result(timeout=timeout)
                except concurrent.futures.TimeoutError:
                    raise TimeoutError(
                        f"No message received within {timeout}s."
                    )
                if item is BeeClient._NOTHING:
                    return
                yield item
        finally:
            executor.shutdown(wait=False)

    @staticmethod
    def respond(message_iterator=None, indices=None, control: Optional[StreamControl] = None):
        """Serialize a handler's response -- ``yield from`` this.

        ``indices`` is the method's table as it is (``rpc_output``), also when it has
        only index 0. For such a table, bee_rpc gets the index from
        the first message with an unguarded ``next()``. Thus a response with no message
        stops with a RuntimeError, not with an empty stream. This method reads the first
        message before bee_rpc does, and sends an empty stream if there is none.
        """
        # A message that holds descriptors goes with its documents as blocks. The bytes
        # that the peer reads are the same (``src/utils/descriptor_blocks.py``).
        message_iterator = descriptor_blocks.wire(message_iterator)
        if isinstance(indices, dict) and set(indices) <= {0} and message_iterator is not None:
            return BeeClient._respond_from_first(message_iterator, indices, control)
        return descriptor_blocks.one_body_each(bee.serialize_to_buffer(
            message_iterator=message_iterator,
            indices=indices,
            control=control,
        ), indices if isinstance(indices, dict) else None)

    @staticmethod
    def _respond_from_first(message_iterator, indices, control):
        iterator = iter(message_iterator)
        first = next(iterator, BeeClient._NOTHING)
        if first is BeeClient._NOTHING:
            return
        yield from bee.serialize_to_buffer(
            message_iterator=itertools.chain([first], iterator),
            indices=dict(indices),
            control=control,
        )

    @staticmethod
    def call(
            method,
            input=None,
            indices_parser=None,
            indices_serializer=None,
            partitions_message_mode_parser: Any = True,
            timeout: Optional[float] = None,
            block_skip: bool = False,
            keep_blocks: bool = False,
            max_dir_size: Optional[int] = None,
            max_inline_size: Optional[int] = None,
    ):
        """The raw response generator -- iterate this for a streamed response
        (``GetService``'s blocks) or hand it straight back to a caller that relays it
        itself (``ServiceTunnel``'s two-way bridge). ``block_skip`` opts into
        bee_rpc's reverse-direction block skipping; see ``client_grpc``'s own
        docstring for what that changes about the request generator's lifetime.

        ``keep_blocks`` reads each response in Dir mode. bee_rpc then saves each block of
        the response in the block directory of this node, and a later call skips it. The
        caller gets the messages, not the directories.

        ``max_inline_size`` is the most bytes of one response that is parsed in memory
        (None: the default of bee_rpc). A larger one raises ``MessageTooLarge``.
        """
        def send(requests, timeout=None):
            return method(descriptor_blocks.one_body_each(requests, indices_serializer), timeout=timeout)

        responses = bee.client_grpc(
            method=send,
            # The documents of a message that holds descriptors go as blocks.
            input=descriptor_blocks.wire(input),
            indices_parser=indices_parser,
            indices_serializer=indices_serializer,
            partitions_message_mode_parser=False if keep_blocks else partitions_message_mode_parser,
            timeout=timeout,
            block_skip=block_skip,
            max_dir_size=max_dir_size,
            max_inline_size=max_inline_size,
        )
        return BeeClient._messages(responses) if keep_blocks else responses

    @staticmethod
    def _messages(responses):
        try:
            for item in responses:
                if isinstance(item, bee.Dir) and item.type is celaut_pb2.Signed:
                    # A Signed Peer: its documents stay on disk, if its wire form permits it.
                    yield received_signed.receive(item)
                else:
                    yield descriptor_blocks.read_message(item)
        finally:
            responses.close()

    @staticmethod
    def call_one(
            method,
            input=None,
            indices_parser=None,
            indices_serializer=None,
            partitions_message_mode_parser: Any = True,
            timeout: Optional[float] = None,
            default=None,
            block_skip: bool = False,
            keep_blocks: bool = False,
            max_dir_size: Optional[int] = None,
            max_inline_size: Optional[int] = None,
    ):
        """The common case: exactly one response message is expected, or
        ``default`` (a closed port, a peer that never answers, ...)."""
        return next(
            BeeClient.call(
                method, input, indices_parser, indices_serializer,
                partitions_message_mode_parser, timeout, block_skip, keep_blocks,
                max_dir_size,
                max_inline_size,
            ),
            default,
        )

    # ------------------------------------------------------------------
    # Named, per-RPC outbound calls -- one per Gateway RPC this node calls on a
    # peer. Every ``client_id``/``peer_id``/``signature`` parameter is optional
    # and, left as "", is simply not attached -- the same "absent, not empty"
    # convention client_gate.require_caller and generate_client_or_pow_required
    # already use.
    # ------------------------------------------------------------------

    @staticmethod
    def get_peer_info(
            channel, client_id: str = "", timeout: Optional[float] = None,
    ) -> Optional[Union[celaut_pb2.Signed, received_signed.ReceivedSigned]]:
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GetPeerInfo,
            input=celaut_pb2.Client(client_id=client_id) if client_id else None,
            indices_serializer=rpc_input("GetPeerInfo"),
            # The Signed Peer holds its documents as blocks. Tell the peer which blocks this
            # node holds, and keep the blocks that it gets.
            block_skip=True,
            keep_blocks=True,
            max_dir_size=receive_limits.PEER_MESSAGE_BYTES,
            indices_parser=rpc_output("GetPeerInfo"),
            timeout=timeout,
        )

    @staticmethod
    def get_reputation_proofs(channel, client_id: str = "", timeout: float = 10):
        """Stream the signed off-chain reputation proofs that a peer holds (#652): its
        own first. The caller bounds their count."""
        return BeeClient.call(
            method=celaut_pb2_grpc.GatewayStub(channel).GetReputationProofs,
            input=celaut_pb2.Client(client_id=client_id) if client_id else None,
            indices_serializer=rpc_input("GetReputationProofs"),
            indices_parser=rpc_output("GetReputationProofs"),
            timeout=timeout,
        )

    @staticmethod
    def push_reputation_proof(
            channel, proof: celaut_pb2.Signed, client_id: str = "",
            timeout: Optional[float] = None,
    ) -> Optional[celaut_pb2.Ack]:
        """Give a peer one signed off-chain reputation proof (#652). Its answer says if it
        took the proof and, if not, why."""
        input_messages = _with_client(proof, client_id)
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).PushReputationProof,
            input=input_messages,
            indices_serializer=rpc_input("PushReputationProof"),
            indices_parser=rpc_output("PushReputationProof"),
            max_inline_size=receive_limits.answer_inline_bytes("PushReputationProof"),
            timeout=timeout,
        )

    @staticmethod
    def get_object(
            channel, digest: celaut_pb2.Hash, client_id: str = "",
            timeout: Optional[float] = None, max_bytes: Optional[int] = None,
    ) -> Optional[bytes]:
        """The object with ``digest`` that a peer publishes, as it sends it. The caller
        checks the digest. A peer that does not hold it raises ``grpc.RpcError`` with
        ``NOT_FOUND``. An answer over ``max_bytes`` raises ``MessageTooLarge``."""
        input_messages = _with_client(digest, client_id)
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GetObject,
            input=input_messages,
            indices_serializer=rpc_input("GetObject"),
            indices_parser=rpc_output("GetObject"),
            timeout=timeout,
            max_inline_size=max_bytes,
        )

    @staticmethod
    def get_successions(channel, client_id: str = "", timeout: float = 10):
        """Stream the successions of an identity that a peer holds (#730, the extension
        ``celaut.succession``). The caller bounds their count.

        The documents of the schemes go as blocks. This tells the peer which blocks this node
        holds, and keeps the blocks that it gets."""
        return BeeClient.call(
            method=succession_pb2_grpc.SuccessionsStub(channel).Get,
            input=celaut_pb2.Client(client_id=client_id) if client_id else None,
            indices_serializer=succession_bee.rpc_input("Get"),
            indices_parser=succession_bee.rpc_output("Get"),
            timeout=timeout,
            block_skip=True,
            keep_blocks=True,
            max_dir_size=receive_limits.PEER_MESSAGE_BYTES,
        )

    @staticmethod
    def push_succession(
            channel, succession: succession_pb2.Succession, client_id: str = "",
            timeout: Optional[float] = None,
    ) -> Optional[celaut_pb2.Ack]:
        """Give a peer one succession (#730). Its answer says if it took it and, if not, why.
        The documents of the schemes go as blocks."""
        items = [celaut_pb2.Client(client_id=client_id)] if client_id else []
        items.append(succession)
        return BeeClient.call_one(
            method=succession_pb2_grpc.SuccessionsStub(channel).Push,
            input=succession_wire.wire(items),
            indices_serializer=succession_bee.rpc_input("Push"),
            indices_parser=succession_bee.rpc_output("Push"),
            max_inline_size=receive_limits.answer_inline_bytes("Push"),
            timeout=timeout,
            # The peer asks this node to skip the blocks that it holds. With no Client it
            # refuses the call, so there is nothing to skip.
            block_skip=bool(client_id),
        )

    @staticmethod
    def list_peers(channel, client_id: str = "", timeout: float = 10):
        """Stream signed third-party advertisements; the caller bounds their count."""
        return BeeClient.call(
            method=celaut_pb2_grpc.GatewayStub(channel).ListPeers,
            input=celaut_pb2.Client(client_id=client_id) if client_id else None,
            indices_serializer=rpc_input("ListPeers"),
            indices_parser=rpc_output("ListPeers"),
            timeout=timeout,
            # The peers hold their documents as blocks. Tell the peer which blocks this node
            # holds, and keep the blocks that it gets.
            block_skip=True,
            keep_blocks=True,
            max_dir_size=receive_limits.PEER_MESSAGE_BYTES,
        )

    @staticmethod
    def introduce_peer(
            channel, peer: Union[celaut_pb2.Signed, descriptor_blocks.SignedBlocks],
            client_id: str = "",
            timeout: Optional[float] = None,
    ) -> Optional[celaut_pb2.Ack]:
        input_messages = _with_client(peer, client_id)
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).IntroducePeer,
            input=input_messages,
            indices_serializer=rpc_input("IntroducePeer"),
            indices_parser=rpc_output("IntroducePeer"),
            max_inline_size=receive_limits.answer_inline_bytes("IntroducePeer"),
            timeout=timeout,
            # The peer asks this node to skip the blocks that it holds. With no Client it
            # refuses the call, so there is nothing to skip.
            block_skip=bool(client_id),
        )

    @staticmethod
    def generate_client(
            channel,
            client_seed: str,
            challenge: str = "",
            pow_solution: str = "",
            binding: Optional[Union[celaut_pb2.Signed, descriptor_blocks.SignedBlocks]] = None,
            timeout: Optional[float] = None,
    ) -> Optional[Union[celaut_pb2.Client, celaut_pb2.PoWRequired]]:
        """``Client & Signed -> Client | PoWRequired``: the ``Client`` first, and then the
        binding, or an empty ``Signed`` when there is none.

        ``client_seed`` is the UUID4 that the caller chose, required; the answer holds the
        ``client_id`` to use from then on;
        ``challenge``/``pow_solution`` are only set on the retry that answers a
        ``PoWRequired`` (issue #361); ``binding``, a ``Signed`` ``Client`` of the caller
        over that same ``client_seed``, optionally proves that the caller is also a known
        peer, so this node can bind the two the moment it creates it (or, once known,
        via ``associate_client``). ``timeout`` (seconds) bounds the wait for the answer;
        None waits as long as the peer does.
        """
        message = celaut_pb2.Client(client_seed=client_seed)
        if challenge:
            message.challenge = challenge
        if pow_solution:
            message.pow_solution = pow_solution
        # The Client goes first: the peer checks the proof of work before it reads the binding.
        # The PoWRequired answer holds blocks. Tell the peer which blocks this node holds, so
        # that it skips them. With block_skip the request stays open until the answer ends, so
        # an empty Signed says that there is no binding.
        # No keep_blocks here, unlike get_peer_info. In Dir mode, bee-rpc 0.0.8 fails to read
        # a PoWRequired ("Invalid block on _.json file"), with or without a skipped block. So
        # this node reads the answer in memory and does not save the blocks that it gets.
        # Those blocks are the texts of the contract. The node has them in its own files
        # (src/utils/descriptor_block_index.py).
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GenerateClient,
            input=[message, binding if binding is not None else celaut_pb2.Signed()],
            indices_parser=rpc_output("GenerateClient"),
            indices_serializer=rpc_input("GenerateClient"),
            timeout=timeout,
            block_skip=True,
        )

    @staticmethod
    def associate_client(
            channel, client_id: str,
            binding: Union[celaut_pb2.Signed, descriptor_blocks.SignedBlocks],
    ) -> Optional[celaut_pb2.Ack]:
        """Ask the node to bind ``client_id`` to this caller: ``binding`` is the
        ``Signed`` ``Client`` of the caller over ``client_id``. The answer is an Ack."""
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).AssociateClient,
            input=[celaut_pb2.Client(client_id=client_id), binding],
            indices_parser=rpc_output("AssociateClient"),
            max_inline_size=receive_limits.answer_inline_bytes("AssociateClient"),
            indices_serializer=rpc_input("AssociateClient"),
        )

    @staticmethod
    def resolve_network(
            channel, network: celaut_pb2.Service.Network, timeout: Optional[float] = None,
            client_id: str = "", extras: Sequence[celaut_pb2.Descriptor] = (),
    ) -> Optional[celaut_pb2.ConfigurationFile.NetworkResolution]:
        """``Client & NetworkResolutionRequest -> NetworkResolution``. ``network`` is in
        catalog form, and it does not change. ``extras`` is the list that
        ``network_domain.local_form`` filled.

        The documents of the request and of the answer go as blocks. With ``block_skip`` each
        side stops the blocks that the other holds, as in ``generate_client`` (no
        ``keep_blocks``, for the same reason). A call with no ``client_id`` has no
        ``block_skip``, as in ``locate_share``: it gets the answer in full."""
        from src.utils import descriptor_file
        request = celaut_pb2.NetworkResolutionRequest(network=network)
        request.bibliography.extend(
            descriptor_file.message_bibliography([request], extras=extras))
        input_messages = _with_client(request, client_id)
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).ResolveNetwork,
            input=input_messages,
            indices_serializer=rpc_input("ResolveNetwork"),
            indices_parser=rpc_output("ResolveNetwork"),
            timeout=timeout,
            block_skip=bool(client_id),
        )

    @staticmethod
    def chat(channel, message: chat_pb2.ChatMessage,
             timeout: Optional[float] = None) -> Optional[chat_pb2.ChatAck]:
        """``celaut.chat.Chat/Send``: a typed call, with no bee-rpc."""
        from protos import chat_pb2_grpc
        return chat_pb2_grpc.ChatStub(channel).Send(message, timeout=timeout)

    @staticmethod
    def locate_share(
            channel, share: "NetworkShare", client_id: str, timeout: Optional[float] = None,
    ) -> Optional[celaut_pb2.ShareLocation]:
        """``Client & ShareLocationRequest -> ShareLocation``: does the peer hold this
        network share now (#268)?

        The documents of the domain go as blocks. With ``block_skip`` the peer stops the
        blocks that it holds, and the request then stays open until the answer ends. A call
        with no ``client_id`` is refused, and has no ``block_skip``."""
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).LocateShare,
            input=[
                celaut_pb2.Client(client_id=client_id),
                share.to_request(),
            ],
            indices_serializer=rpc_input("LocateShare"),
            indices_parser=rpc_output("LocateShare"),
            max_inline_size=receive_limits.answer_inline_bytes("LocateShare"),
            timeout=timeout,
            block_skip=bool(client_id),
        )

    @staticmethod
    def get_metrics(channel, token: str, timeout: Optional[float] = None) -> celaut_pb2.InstanceState:
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GetMetrics,
            input=celaut_pb2.TokenMessage(token=token),
            indices_serializer=rpc_input("GetMetrics"),
            indices_parser=rpc_output("GetMetrics"),
            timeout=timeout,
        )

    @staticmethod
    def get_client_metrics(channel, client_id: str, timeout: Optional[float] = None) -> celaut_pb2.Amount:
        """``Client -> Amount``: the balance of the client on the node at ``channel``."""
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GetClientMetrics,
            input=celaut_pb2.Client(client_id=client_id),
            indices_serializer=rpc_input("GetClientMetrics"),
            indices_parser=rpc_output("GetClientMetrics"),
            max_inline_size=receive_limits.answer_inline_bytes("GetClientMetrics"),
            timeout=timeout,
        )

    @staticmethod
    def get_chat_thread(channel, client_id: str, after_sequence: int = 0,
                        timeout: Optional[float] = None) -> chat_pb2.ChatThread:
        """``celaut.chat.Chat/GetThread``: the support thread of the client, with a typed
        ``ChatThreadRequest`` that holds the ``Client``."""
        from protos import chat_pb2_grpc
        return chat_pb2_grpc.ChatStub(channel).GetThread(
            chat_pb2.ChatThreadRequest(after_sequence=after_sequence,
                                       client=celaut_pb2.Client(client_id=client_id)),
            timeout=timeout)

    @staticmethod
    def get_balance_statement(channel, client_id: str, token: str = "",
                              from_seq: int = 0, to_seq: int = 0,
                              timeout: Optional[float] = None,
                              instance_ref="",
                              remaining_hops: Optional[int] = None
                              ) -> Optional[celaut_pb2.Signed]:
        """``Client & BalanceStatementRequest -> Signed BalanceStatement`` (#570). ``token``
        names a child of the client; empty reads the account of the client. The range
        is by seq: ``from_seq`` 0 asks only for the head, ``to_seq`` 0 for up to it.
        ``instance_ref`` asks for a descendant of that account instead (#631), with the
        hop budget ``remaining_hops`` (None: the budget of the receiver)."""
        request = celaut_pb2.BalanceStatementRequest(
            token=token, from_seq=int(from_seq), to_seq=int(to_seq),
        )
        if instance_ref:
            # A Hash, or the lowercase hexadecimal of an instance_ref (blake2b-256).
            if isinstance(instance_ref, str):
                from src.database import ledger
                instance_ref = ledger.to_hash(instance_ref)
            request.instance_ref.CopyFrom(instance_ref)
        if remaining_hops is not None:
            from src.utils import descriptor_file, policies
            request.policies.append(policies.hops_policy(remaining_hops))
            request.bibliography.extend(descriptor_file.message_bibliography([request]))
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GetBalanceStatement,
            input=[
                celaut_pb2.Client(client_id=client_id),
                request,
            ],
            indices_serializer=rpc_input("GetBalanceStatement"),
            indices_parser=rpc_output("GetBalanceStatement"),
            timeout=timeout,
        )

    @staticmethod
    def generate_deposit_token(channel, client_id: str) -> Optional[celaut_pb2.TokenMessage]:
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GenerateDepositToken,
            input=celaut_pb2.Client(client_id=client_id),
            indices_serializer=rpc_input("GenerateDepositToken"),
            indices_parser=rpc_output("GenerateDepositToken"),
            max_inline_size=receive_limits.answer_inline_bytes("GenerateDepositToken"),
        )

    @staticmethod
    def payable(channel, payment: celaut_pb2.Payment, client_id: str) -> None:
        """``Client & Payment -> Empty``. The peer gates Payable like every RPC but
        GenerateClient (``client_gate.read_caller``: Client at 2 and first, payload at 1),
        so a Payment sent without a Client is refused before it is ever read.

        The Payment holds the documents of the contract as blocks. The peer asks this
        node to skip the blocks that it holds, so ``block_skip`` is on. The peer stops
        reading at the Payment."""
        BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).Payable,
            input=[celaut_pb2.Client(client_id=client_id), payment],
            indices_serializer=rpc_input("Payable"),
            indices_parser=rpc_output("Payable"),
            max_inline_size=receive_limits.answer_inline_bytes("Payable"),
            block_skip=True,
        )

    @staticmethod
    def get_resource_availability(
            channel,
            request: Union[celaut_pb2.Service.Container, celaut_pb2.ArchitectureResources],
            timeout: Optional[float] = None,
            client_id: str = "",
    ) -> Optional[celaut_pb2.ResourceAvailability]:
        """``Client & ResourceAvailabilityRequest -> ResourceAvailability``: could the peer
        run one instance of this container, of this architecture (#459)? ``request`` is in
        catalog form, and it does not change.

        The documents go as blocks. With ``block_skip`` the peer stops the blocks that it
        holds, as in ``locate_share``."""
        from src.utils import descriptor_file
        # The wire message holds a Service.Container. A question written as an
        # ArchitectureResources is sent as the container of that shape.
        if isinstance(request, celaut_pb2.ArchitectureResources):
            from src.utils.cost_functions.architecture_resources import container_of_question
            request = container_of_question(request)
        request = celaut_pb2.ResourceAvailabilityRequest(container=request)
        request.bibliography.extend(descriptor_file.message_bibliography([request]))
        input_messages = _with_client(request, client_id)
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GetResourceAvailability,
            input=input_messages,
            indices_serializer=rpc_input("GetResourceAvailability"),
            indices_parser=rpc_output("GetResourceAvailability"),
            timeout=timeout,
            block_skip=bool(client_id),
        )

    @staticmethod
    def get_service_estimated_cost(
            channel, message_iterator, timeout: Optional[float] = None,
            block_skip: bool = True,
    ) -> Optional[celaut_pb2.Signed]:
        """The offer of the peer: a ``Signed`` ``EstimatedCost``
        (``signed_offer.verify`` opens it).

        ``message_iterator`` is a ``rpc_input("GetServiceEstimatedCost")``-shaped envelope
        (``src.utils.utils.service_extended``'s output) -- the same one used to
        quote and to actually launch, so a quote and the launch it precedes are
        always priced off the same declaration.

        Give ``block_skip=False`` when the request has only the hashes of the service.
        With ``block_skip`` the request stays open until the answer ends. A node that does
        not have the service waits for the end of the request before it says so, and the
        call then waits until its deadline.
        """
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).GetServiceEstimatedCost,
            input=message_iterator,
            indices_parser=rpc_output("GetServiceEstimatedCost"),
            indices_serializer=rpc_input("GetServiceEstimatedCost"),
            timeout=timeout,
            # The peer says which blocks of the Service it holds, and this node stops
            # sending them (issue #371). A peer that does not say it gets them all.
            block_skip=block_skip,
        )

    @staticmethod
    def start_service(channel, message_iterator, timeout: Optional[float] = None) -> celaut_pb2.ServiceInstance:
        """No default: a peer that sends nothing back is this call's failure to
        report, not a "no instance" this node can quietly treat as one.
        """
        return next(BeeClient.call(
            method=celaut_pb2_grpc.GatewayStub(channel).StartService,
            input=message_iterator,
            indices_parser=rpc_output("StartService"),
            indices_serializer=rpc_input("StartService"),
            timeout=timeout,
            # As in ``get_service_estimated_cost``: the Service may go with the call.
            block_skip=True,
        ))

    @staticmethod
    def stop_service(channel, token: str, client_id: str = "") -> Optional[celaut_pb2.Refund]:
        """``Client & TokenMessage -> Refund``. ``client_id`` is who started the instance
        when that is a client of the node at ``channel`` -- for a child that this node
        delegated there, this node's own client_id on that peer. Empty sends only the
        token, which is enough for an instance whose father is not a client (#597)."""
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).StopService,
            input=_with_client(celaut_pb2.TokenMessage(token=token), client_id),
            indices_serializer=rpc_input("StopService"),
            indices_parser=rpc_output("StopService"),
            max_inline_size=receive_limits.answer_inline_bytes("StopService"),
        )

    @staticmethod
    def modify_deposit(
            channel, difference: celaut_pb2.Amount, service_token: str,
            timeout: Optional[float] = None, client_id: str = "",
    ) -> Optional[celaut_pb2.Ack]:
        """``Client & ModifyDepositInput -> Ack``. ``client_id`` as in
        ``stop_service``: both signs of ``difference`` need it when the father is a client."""
        return BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(channel).ModifyDeposit,
            input=_with_client(
                celaut_pb2.ModifyDepositInput(difference=difference, service_token=service_token),
                client_id,
            ),
            indices_serializer=rpc_input("ModifyDeposit"),
            indices_parser=rpc_output("ModifyDeposit"),
            max_inline_size=receive_limits.answer_inline_bytes("ModifyDeposit"),
            timeout=timeout,
        )

    @staticmethod
    def get_service(
            channel,
            hash_message: celaut_pb2.Hash,
            client_id: str = "",
            timeout: Optional[float] = None,
            tap=None,
            block_skip: bool = True,
    ):
        """Streamed, and the response can be large (a whole packed service), so this
        returns the raw generator -- iterate it -- rather than collapsing it into one
        message the way ``call_one`` does for everything else here.

        ``client_id``, like everywhere else in this file, is "absent, not empty": a
        ``Client(client_id="")`` would not even be a no-op to send -- protobuf
        serializes an all-default message to zero bytes, which bee_rpc's framing
        cannot tell apart from no message at all, so omitting it costs nothing.
        The ``Client`` goes first. ``GetServiceIterable`` refuses a caller that is not
        a local instance and sends no ``Client``.
        """
        input_messages = [celaut_pb2.Client(client_id=client_id), hash_message] if client_id \
            else hash_message
        method = celaut_pb2_grpc.GatewayStub(channel).GetService
        if tap is not None:
            # ``tap`` sees every buffer of the response before bee_rpc parses it. The
            # filter that keeps a service without its filesystem is one
            # (``omit_filesystem.OmitSession.tap``).
            stub_method = method

            def method(request_iterator, timeout=None):
                return tap(stub_method(request_iterator, timeout=timeout))
        return BeeClient.call(
            method=method,
            input=input_messages,
            indices_serializer=rpc_input("GetService"),
            indices_parser=rpc_output("GetService"),
            max_inline_size=receive_limits.answer_inline_bytes("GetService"),
            # A copy: bee-rpc adds its own index 0 to the dict it is handed.
            partitions_message_mode_parser=dict(GetService_output_message_mode),
            # Tell the peer which blocks of what it sends we already hold, so it
            # stops mid-block instead of us draining and discarding bytes it did
            # not need to send (issue #371). Ignored by a peer that does not
            # honour it, in which case the response arrives in full as before.
            # Off when the caller reads the whole response to hash it, because a block
            # that the peer skips cannot be hashed.
            block_skip=block_skip,
            timeout=timeout,
            max_dir_size=receive_limits.service_bytes(),
        )

    @staticmethod
    def service_tunnel(channel, outbound):
        """A two-way byte pipe, not a request/response -- returns the raw generator
        for the caller to relay itself in both directions.
        """
        return BeeClient.call(
            method=celaut_pb2_grpc.GatewayStub(channel).ServiceTunnel,
            input=outbound,
            indices_parser=rpc_output("ServiceTunnel"),
            indices_serializer=rpc_input("ServiceTunnel"),
        )
