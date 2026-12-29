"""``Get`` and ``Push`` of ``celaut.succession.Successions`` (#730), behind the same caller gate
as the reputation proofs (``client_gate.require_caller``), and the limits of
``reputation_system.successions`` on top of it. A refusal is decided before the node reads a
succession from the database or checks a signature, and the bytes of a pushed succession count
against the client also when it is refused, so a client cannot push invalid ones for free."""
from __future__ import annotations

from bee_rpc.control import StreamControl

from protos import celaut_pb2, succession_pb2
from protos.succession_bee import Push_input_message_mode, rpc_input, rpc_output
from src.gateway.client_gate import (
    ClientRequired, read_request_skipping, require_caller, simple_rpc_timeout_seconds)
from src.reputation_system import offchain_limits, successions
from src.utils import logger as log
from src.utils import descriptor_blocks, receive_limits, succession_wire
from src.utils.bee_client import BeeClient


class GetSuccessionsIterable:
    def __init__(self, request_iterator, context):
        self.request_iterator = request_iterator
        self.context = context
        self.sent_bytes = 0

    def _successions(self, caller: str, max_bytes: int):
        try:
            for succession in successions.serve(max_bytes):
                if not self.context.is_active():
                    return
                self.sent_bytes += succession.ByteSize()
                yield succession
        finally:
            successions.charge_pull(caller, self.sent_bytes)

    def __iter__(self):
        # The documents of the schemes go as blocks. The control carries the blocks that the
        # caller holds, so this node does not send them again.
        control = StreamControl()
        client = BeeClient.parse_one(
            self.request_iterator, indices=rpc_input("Get"),
            timeout=simple_rpc_timeout_seconds(), control=control,
            max_inline_size=receive_limits.request_inline_bytes("Get"),
        )
        caller = require_caller(self.context, client.client_id if client else "")
        try:
            max_bytes = successions.admit_pull(caller)
        except offchain_limits.Refused as e:
            raise ClientRequired(str(e))
        control.watch()
        yield from BeeClient.respond(
            succession_wire.wire(self._successions(caller, max_bytes)),
            indices=rpc_output("Get"), control=control)


def _ack(reason: str = "") -> celaut_pb2.Ack:
    return celaut_pb2.Ack(accepted=not reason, reason=reason)


class PushSuccessionIterable:
    def __init__(self, request_iterator, context):
        self.request_iterator = request_iterator
        self.context = context

    def _read(self):
        """Read the request. Use it with ``yield from``: it asks the sender to skip the blocks
        that this node holds. The value is ``(succession or None, client_id)``."""
        state = {"succession": None, "client_id": "", "has_client": False}

        def handle(message):
            # A succession comes as a Dir: its bodies are blocks (``succession_wire``).
            message = descriptor_blocks.read_message(message)
            if isinstance(message, celaut_pb2.Client):
                state["client_id"], state["has_client"] = message.client_id, True
            elif isinstance(message, succession_pb2.Succession) and state["succession"] is None:
                state["succession"] = message
            # It stops when it holds the succession and the Client.
            return 0.0 if state["succession"] is not None and state["has_client"] else None

        yield from read_request_skipping(
            self.request_iterator, rpc_input("Push"), StreamControl(), handle,
            timeout=simple_rpc_timeout_seconds(),
            partitions_message_mode=dict(Push_input_message_mode),
            max_dir_size=receive_limits.PEER_MESSAGE_BYTES)
        return state["succession"], state["client_id"]

    def _answer(self, succession, caller: str) -> celaut_pb2.Ack:
        try:
            left = successions.admit_push(caller)
        except offchain_limits.Refused as e:
            return _ack(str(e))
        if succession is None:
            return _ack("no succession in the call")
        size = succession.ByteSize()
        successions.charge_push(caller, size)
        if size > left:
            return _ack("over the bytes that this client may push for now")
        why = successions.receive(succession)
        if why:
            log.LOGGER(f"[SUCCESSION] refused a pushed succession: {why}")
        return _ack(why or "")

    def __iter__(self):
        succession, client_id = yield from self._read()
        caller = require_caller(self.context, client_id)
        yield from BeeClient.respond(self._answer(succession, caller),
                                     indices=rpc_output("Push"))
