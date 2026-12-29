"""``Get`` and ``Push`` of ``celaut.succession.Successions`` (#730), behind the same caller gate
as the reputation proofs (``client_gate.read_caller``), and the limits of
``reputation_system.successions`` on top of it. A refusal is decided before the node reads a
succession from the database or checks a signature, and the bytes of a pushed succession count
against the client also when it is refused, so a client cannot push invalid ones for free."""
from __future__ import annotations

from bee_rpc.control import StreamControl

from protos import celaut_pb2, succession_pb2
from protos.succession_bee import Push_input_message_mode, rpc_input, rpc_output
from src.gateway.client_gate import (
    ClientRequired, read_caller, read_request_skipping, refuse_late_client,
    simple_rpc_timeout_seconds)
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
        identified, request = read_caller(self.request_iterator, self.context, "Get")
        caller = identified.id
        try:
            max_bytes = successions.admit_pull(caller)
        except offchain_limits.Refused as e:
            raise ClientRequired(str(e))
        control.watch(request)
        yield from BeeClient.respond(
            succession_wire.wire(self._successions(caller, max_bytes)),
            indices=rpc_output("Get"), control=control)


def _ack(reason: str = "") -> celaut_pb2.Ack:
    return celaut_pb2.Ack(accepted=not reason, reason=reason)


class PushSuccessionIterable:
    def __init__(self, request_iterator, context):
        self.request_iterator = request_iterator
        self.context = context

    def _read(self, request):
        """Read the request after the ``Client``. Use it with ``yield from``: it asks the
        sender to skip the blocks that this node holds. The value is ``succession or None``."""
        state = {"succession": None}

        def handle(message):
            # A succession comes as a Dir: its bodies are blocks (``succession_wire``).
            message = descriptor_blocks.read_message(message)
            refuse_late_client(message)
            if isinstance(message, succession_pb2.Succession):
                state["succession"] = message
            # It stops when it holds the succession.
            return 0.0 if state["succession"] is not None else None

        yield from read_request_skipping(
            request, rpc_input("Push"), StreamControl(), handle,
            timeout=simple_rpc_timeout_seconds(),
            partitions_message_mode=dict(Push_input_message_mode),
            max_dir_size=receive_limits.PEER_MESSAGE_BYTES)
        return state["succession"]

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
        # The Client is checked before the succession: it writes to disk.
        identified, request = read_caller(self.request_iterator, self.context, "Push")
        caller = identified.id
        succession = yield from self._read(request)
        yield from BeeClient.respond(self._answer(succession, caller),
                                     indices=rpc_output("Push"))
