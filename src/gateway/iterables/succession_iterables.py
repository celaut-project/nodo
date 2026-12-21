"""``Get`` and ``Push`` of ``celaut.succession.Successions`` (#730), behind the same caller gate
as the reputation proofs (``client_gate.require_caller``), and the limits of
``reputation_system.successions`` on top of it. A refusal is decided before the node reads a
succession from the database or checks a signature, and the bytes of a pushed succession count
against the client also when it is refused, so a client cannot push invalid ones for free."""
from __future__ import annotations

from protos import celaut_pb2, succession_pb2
from protos.succession_bee import rpc_input, rpc_output
from src.gateway.client_gate import ClientRequired, require_caller, simple_rpc_timeout_seconds
from src.reputation_system import offchain_limits, successions
from src.utils import logger as log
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
        client = BeeClient.parse_one(
            self.request_iterator, indices=rpc_input("Get"),
            timeout=simple_rpc_timeout_seconds(),
        )
        caller = require_caller(self.context, client.client_id if client else "")
        try:
            max_bytes = successions.admit_pull(caller)
        except offchain_limits.Refused as e:
            raise ClientRequired(str(e))
        yield from BeeClient.respond(self._successions(caller, max_bytes),
                                     indices=rpc_output("Get"))


def _ack(reason: str = "") -> celaut_pb2.Ack:
    return celaut_pb2.Ack(accepted=not reason, reason=reason)


class PushSuccessionIterable:
    def __init__(self, request_iterator, context):
        self.request_iterator = request_iterator
        self.context = context

    def _parse(self):
        payload, client_id = None, ""
        for message in BeeClient.parse(
                self.request_iterator, indices=rpc_input("Push"),
                timeout=simple_rpc_timeout_seconds()):
            if isinstance(message, celaut_pb2.Client):
                client_id = message.client_id
            elif isinstance(message, succession_pb2.Succession):
                payload = message
        return payload, client_id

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
        succession, client_id = self._parse()
        caller = require_caller(self.context, client_id)
        yield from BeeClient.respond(self._answer(succession, caller),
                                     indices=rpc_output("Push"))
