"""Execution receipts (#419, docs/EXECUTION_RECEIPTS.md): what a node signs about one
execution that it runs, so that a client can hold it up against the node.

A receipt is a ``Signed`` (REASON 6.2) of one of three messages:

* ``celaut.StartReceipt``: in ``ServiceInstance.receipt``, and in the balance statement
  (``BalanceStatement.receipts``). It names the service, a salted digest of the
  environment variables that the service got, what the start charged, and what the node
  reserved.
* ``celaut.TunnelCheckpoint``: on a ``ServiceTunnel`` stream (index 2), from time to time.
* ``celaut.observe.ObserveCheckpoint``: on an ``Observe`` stream (kind ``receipt``).

A checkpoint gives the counters and two hash chains of the stream: one over the events
into the instance, one over the events out of it. The last checkpoint of a stream has
``close``. The kinds ``start``, ``checkpoint`` and ``close`` of this module are names for a
reader of :class:`Receipt`, not fields of the wire.

The node signs the exact bytes of a ``Signed.Body`` (``src/identity/signed.py``). The
celaut-gateway layer gives the canonical text of the environment variables
(``envs_digest``) and the step of a chain (``event_chain``). Every hash of a receipt is
Blake2b-256, and its ``Hash.type`` is the digest of the empty input
(:data:`BLAKE2B_TYPE`).

Verification needs no database, no config and no daemon: :func:`problems`,
:func:`verify`, :func:`check_sequence` and the chain functions only read the message.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from typing import Callable, Dict, Iterable, List, Mapping, NamedTuple, Optional, Sequence, Tuple


from protos import celaut_pb2
from protos import observe_pb2
from protos import registry_pb2
from src.identity import signed as signed_mod
from src.identity.node_identity import normalize_public_key_hex
from src.utils.integer_text import integer_of
from src.utils.received_signed import ReceivedSigned

KIND_START = "start"
KIND_CHECKPOINT = "checkpoint"
KIND_CLOSE = "close"
KINDS = (KIND_START, KIND_CHECKPOINT, KIND_CLOSE)

PLANE_TUNNEL = "tunnel"
PLANE_OBSERVE = "observe"
PLANES = (PLANE_TUNNEL, PLANE_OBSERVE)

# What a stream lets the node see (docs/EXECUTION_RECEIPTS.md, "four planes"). A reader
# must not take a receipt for more than its coverage says. A TunnelCheckpoint has no
# coverage field: a tunnel always covers the messages of its caller.
COVERAGE_CLIENT_TUNNEL = "client-tunnel"
# The packets that the capture got, with the bytes it holds. Not "full": the capture
# keeps at most its snap length of a frame, and the kernel drops packets when the
# reader is slow. So this coverage is not proof that the instance sent nothing else.
COVERAGE_TAP = "instance-tap"
COVERAGE_COUNTERS = "counters-only"
COVERAGES = (COVERAGE_CLIENT_TUNNEL, COVERAGE_TAP, COVERAGE_COUNTERS)
PLANE_COVERAGES = {
    PLANE_TUNNEL: (COVERAGE_CLIENT_TUNNEL,),
    PLANE_OBSERVE: (COVERAGE_TAP, COVERAGE_COUNTERS),
}

# The two chains of a stream. "in" is into the instance (caller -> service, or a packet
# with direction IN), "out" is out of it.
DIRECTION_IN = "in"
DIRECTION_OUT = "out"
DIRECTIONS = (DIRECTION_IN, DIRECTION_OUT)

# Where an environment variable came from. Today every entry is "client": the node puts
# its network resolution and its dependency wiring in /__config__, not in the env map.
ORIGIN_CLIENT = "client"
ORIGIN_NODE = "node"

# The head of a chain with no event yet: as many zeros as the digest has hex digits.
CHAIN_GENESIS = "0" * 64

ENVS_SALT_BYTES = 16
SESSION_BYTES = 16

# How often a stream gets a checkpoint, by default: after this many bytes of new
# traffic, or after this many seconds with new traffic, whichever comes first.
DEFAULT_CHECKPOINT_BYTES = 1024 * 1024
DEFAULT_CHECKPOINT_SECONDS = 5.0

DIGEST_BYTES = 32
BLAKE2B_TYPE = hashlib.blake2b(b"", digest_size=DIGEST_BYTES).digest()

# The type of the content of each receipt, by its kind of stream.
START_TYPE = "celaut.StartReceipt"
TUNNEL_TYPE = "celaut.TunnelCheckpoint"
OBSERVE_TYPE = "celaut.observe.ObserveCheckpoint"
_CLASSES = {
    START_TYPE: celaut_pb2.StartReceipt,
    TUNNEL_TYPE: celaut_pb2.TunnelCheckpoint,
    OBSERVE_TYPE: observe_pb2.ObserveCheckpoint,
}


def _blake2b_256(data: bytes) -> bytes:
    return hashlib.blake2b(data, digest_size=DIGEST_BYTES).digest()


def _hex_text(text: str) -> str:
    """Lowercase hex of the UTF-8 of ``text``; empty for an empty text."""
    return text.encode("utf-8").hex()


def as_hash(hex_digest: str) -> celaut_pb2.Hash:
    """A Blake2b-256 digest (lowercase hex) as a ``celaut.Hash``."""
    return celaut_pb2.Hash(type=BLAKE2B_TYPE, value=bytes.fromhex(hex_digest))


def hash_hex(value: celaut_pb2.Hash) -> str:
    """The value of a Blake2b-256 ``Hash`` in lowercase hex; empty for another type."""
    if bytes(value.type) != BLAKE2B_TYPE or len(bytes(value.value)) != DIGEST_BYTES:
        return ""
    return bytes(value.value).hex()


# ---------------------------------------------------------------------------------
# The parts of a receipt
# ---------------------------------------------------------------------------------

def execution_name(token: str, peer_id: str) -> str:
    """``blake2b_256(token || signer)``, lowercase hex: how a receipt names an execution.

    ``token`` is the instance token as the UTF-8 bytes of the string that the client got
    in ``ServiceInstance.token``. ``peer_id`` is the public key of the node, and its **32
    raw bytes** go in (``Signed.Body.signer``), so the spelling of the hex cannot change
    the name. The client knows its token and calculates the name again.
    """
    key = normalize_public_key_hex(peer_id)
    if key is None:
        raise ValueError(f"Not an identity public key: {peer_id!r}")
    return _blake2b_256(str(token).encode("utf-8") + bytes.fromhex(key)).hex()


EXECUTION_REF_PREFIX = "celaut-execution-ref:"


def execution_name_by_ref(instance_ref: str, peer_id: str) -> str:
    """``blake2b_256("celaut-execution-ref:" + instance_ref || signer)``, lowercase hex.

    The name of an execution in the receipts of a descendant ``TunnelRequest`` (#631):
    the caller holds the ``instance_ref`` of the descendant, never its token.
    """
    key = normalize_public_key_hex(peer_id)
    if key is None:
        raise ValueError(f"Not an identity public key: {peer_id!r}")
    return _blake2b_256(
        (EXECUTION_REF_PREFIX + str(instance_ref)).encode("utf-8") + bytes.fromhex(key)
    ).hex()


def canonical_envs(envs: Mapping[str, bytes], origins: Optional[Mapping[str, str]] = None) -> str:
    """The canonical text of an environment-variable map (celaut-gateway,
    ``envs_digest``): one entry per variable, sorted by the UTF-8 bytes of its name,
    joined by ``/``; an entry is ``origin "~" hex(UTF-8(name)) "~" hex(value)``.

    ``value`` is the raw bytes that the service got, never a decoded text.
    """
    origins = origins or {}
    entries = []
    for name in sorted(envs, key=lambda key: str(key).encode("utf-8")):
        origin = origins.get(name, ORIGIN_CLIENT)
        if origin not in (ORIGIN_CLIENT, ORIGIN_NODE):
            raise ValueError(f"Unknown origin {origin!r} for {name!r}.")
        entries.append(f"{origin}~{_hex_text(str(name))}~{bytes(envs[name]).hex()}")
    return "/".join(entries)


def envs_digest(envs: Mapping[str, bytes], salt: bytes,
                origins: Optional[Mapping[str, str]] = None) -> str:
    """``blake2b_256(salt || UTF-8(canonical_envs))``, lowercase hex.

    The salt (``ServiceInstance.envs_salt``) is outside the signed body, so a client can
    publish the receipt without it. It is always :data:`ENVS_SALT_BYTES` long, and a
    verifier refuses another length (:func:`envs_match`).
    """
    return _blake2b_256(bytes(salt) + canonical_envs(envs, origins).encode("utf-8")).hex()


def chain_link(prev: str, seq: int, direction: str, length: int, payload_digest: str) -> str:
    """The head of a chain after one more event (celaut-gateway, ``event_chain``)::

        blake2b_256(UTF-8(prev "|" seq "|" direction "|" length "|" payload_digest))
    """
    text = f"{prev}|{int(seq)}|{direction}|{int(length)}|{payload_digest}"
    return _blake2b_256(text.encode("utf-8")).hex()


def payload_digest(payload: bytes) -> str:
    return _blake2b_256(bytes(payload)).hex()


def replay_chain(events: Iterable, direction: str) -> Tuple[int, int, str]:
    """``(events, bytes, head)`` of one chain, from what the client saw.

    ``events`` is the payloads in the order that they crossed (``bytes``), or
    ``(length, payload)`` pairs where the length differs from the payload (a capture
    cut at its snap length).
    """
    head, count, total = CHAIN_GENESIS, 0, 0
    for event in events:
        length, payload = (len(event), event) if isinstance(event, (bytes, bytearray)) \
            else (int(event[0]), event[1])
        count += 1
        total += length
        head = chain_link(head, count, direction, length, payload_digest(payload))
    return count, total, head


def event_chain(events: int, length: int, head: str) -> celaut_pb2.EventChain:
    return celaut_pb2.EventChain(events=int(events), bytes=int(length), head=as_hash(head))


def receipt_digest(receipt: celaut_pb2.Signed) -> str:
    """Blake2b-256 of the signed bytes (``Signed.body``), lowercase hex: one receipt, one
    digest. The ledger writes it in the cause of a movement, so the signed chain of the
    account commits to the receipt."""
    if isinstance(receipt, ReceivedSigned):
        with receipt.body_bytes() as raw:
            return hashlib.blake2b(raw, digest_size=32).hexdigest()
    return _blake2b_256(bytes(receipt.body)).hex()


# ---------------------------------------------------------------------------------
# The signer
# ---------------------------------------------------------------------------------

Signer = Callable[[object], Optional[celaut_pb2.Signed]]

_node_key: Optional[Tuple[str, object]] = None
_node_key_lock = threading.Lock()


def _node_identity_key() -> Optional[Tuple[str, object]]:
    """This node's key, or None. Never raises: every start and every tunnel asks for it
    (the execution name in the ledger), and a receipt is not a reason to fail them."""
    global _node_key
    with _node_key_lock:
        if _node_key is None:
            try:
                from src.identity.node_identity import _cached_keypair, get_identity_mnemonic
                mnemonic = get_identity_mnemonic()
                if mnemonic:
                    _node_key = _cached_keypair(mnemonic)
            except Exception as e:
                from src.utils.logger import LOGGER
                LOGGER(f"[receipts] Cannot read the identity key: {e}. No receipts.")
        return _node_key


def key_signer(private_key) -> Signer:
    """A signer that wraps a receipt in a ``Signed`` with ``private_key``."""
    return lambda content: signed_mod.wrap_with(content, private_key)


def node_signer() -> Optional[Signer]:
    """A signer with this node's identity key, or None if the node has none."""
    key = _node_identity_key()
    if key is None:
        return None
    return key_signer(key[1])


def node_peer_id() -> Optional[str]:
    key = _node_identity_key()
    return key[0] if key is not None else None


def node_execution_name(token: str) -> Optional[str]:
    """The execution name of ``token`` on this node, or None if the node has no key.

    The ledger writes it in the cause of the ``start`` and ``tunnel`` movements of the
    instance, so that a reader of a balance statement and of a receipt can see that
    they are about the same execution.
    """
    peer_id = node_peer_id()
    return execution_name(token, peer_id) if peer_id else None


class Start(NamedTuple):
    """A signed ``StartReceipt``, and the salt of its ``envs_digest``
    (``ServiceInstance.envs_salt``, outside the signature)."""
    signed: celaut_pb2.Signed
    salt: bytes


def start_receipt(
        token: str,
        service_id: celaut_pb2.Hash,
        envs: Mapping[str, bytes],
        initial_mu: int,
        *,
        origins: Optional[Mapping[str, str]] = None,
        signer: Optional[Signer] = None,
        peer_id: Optional[str] = None,
        ts: Optional[int] = None,
        salt: Optional[bytes] = None,
        reserved: Optional[Iterable[celaut_pb2.Quantity]] = None,
        resources: Optional[registry_pb2.Sysresources] = None,
        facts: Iterable[celaut_pb2.Policy] = (),
        disk_shares: bool = False,
) -> Optional[Start]:
    """The signed ``StartReceipt`` of an instance and its salt, or None with no key.

    ``envs`` is the map that the service got. ``reserved`` (or ``resources``, which gives
    the same list by its formals) is what the node reserved: the resolved figures, with
    the floors applied. Both are absent when this node gave the start to a peer: it does
    not attest what it did not do. ``facts`` are the other facts of the start
    (``facts/start_receipt/``).
    """
    if signer is None:
        signer, peer_id = node_signer(), node_peer_id()
    if signer is None or not peer_id:
        return None
    salt = os.urandom(ENVS_SALT_BYTES) if salt is None else bytes(salt)
    content = celaut_pb2.StartReceipt(
        ts=int(time.time()) if ts is None else int(ts),
        execution_name=as_hash(execution_name(token, peer_id)),
        service_id=service_id,
        envs_digest=as_hash(envs_digest(envs, salt, origins)),
        initial_mu=celaut_pb2.Amount(n=str(int(initial_mu))),
        facts=list(facts),
    )
    if reserved is None and resources is not None:
        from src.utils import quantities
        reserved = quantities.resource_quantities(resources, disk_shares)
    if reserved is not None:
        content.reserved.extend(reserved)
    signed = signer(content)
    if signed is None:
        return None
    return Start(signed, salt)


# ---------------------------------------------------------------------------------
# The chains of a stream
# ---------------------------------------------------------------------------------

_intervals: Optional[Tuple[int, float]] = None


def checkpoint_intervals() -> Tuple[int, float]:
    """``(bytes, seconds)`` from ``receipts.CHECKPOINT_BYTES`` / ``CHECKPOINT_SECONDS``.

    Read once per process. Anything unreadable or not positive takes the default: the
    intervals are a policy, and a bad value must not stop a tunnel.
    """
    global _intervals
    if _intervals is not None:
        return _intervals
    every_bytes, every_seconds = DEFAULT_CHECKPOINT_BYTES, DEFAULT_CHECKPOINT_SECONDS
    try:
        from src.utils.config import ConfigManager
        config = ConfigManager()
        every_bytes = int(config.get("receipts.CHECKPOINT_BYTES", every_bytes))
        every_seconds = float(config.get("receipts.CHECKPOINT_SECONDS", every_seconds))
    except Exception:
        pass
    _intervals = (
        every_bytes if every_bytes > 0 else DEFAULT_CHECKPOINT_BYTES,
        every_seconds if every_seconds > 0 else DEFAULT_CHECKPOINT_SECONDS,
    )
    return _intervals


class ReceiptChain:
    """The two hash chains and the checkpoints of one stream.

    ``record`` is called after a successful ``TrafficMeter.add`` from both threads of a
    tunnel (or from the Observe loop), so it holds a lock. ``checkpoint`` is called by
    the thread that writes the response, when :meth:`due` says so, and once at the end
    with ``final=True`` for the last one (``close``). Nothing is sent after it.

    ``checkpoint`` signs first and changes the state after. If the signer fails, the
    state stays as it was, the stream goes on with no receipt, and the next try waits
    one ``every_seconds``.
    """

    def __init__(
            self,
            token: str,
            plane: str,
            coverage: str,
            *,
            port: int = 0,
            capture_mode: str = "",
            degraded_reason: str = "",
            signer: Signer,
            peer_id: str,
            every_bytes: int = DEFAULT_CHECKPOINT_BYTES,
            every_seconds: float = DEFAULT_CHECKPOINT_SECONDS,
            clock: Callable[[], float] = time.time,
            monotonic: Callable[[], float] = time.monotonic,
            session: Optional[bytes] = None,
            instance_ref: Optional[str] = None,
    ) -> None:
        if plane not in PLANES:
            raise ValueError(f"Unknown plane {plane!r}.")
        # A stream of a descendant TunnelRequest names the execution by the instance_ref
        # that the caller gave, and ``token`` is not used for the name (#631).
        self.name = (execution_name_by_ref(instance_ref, peer_id) if instance_ref
                     else execution_name(token, peer_id))
        self.plane = plane
        self.coverage = coverage
        self.port = int(port)
        self.capture_mode = capture_mode
        self.degraded_reason = degraded_reason
        self.session = bytes(session) if session is not None else os.urandom(SESSION_BYTES)
        self._signer = signer
        self._every_bytes = every_bytes
        self._every_seconds = every_seconds
        self._clock = clock
        self._monotonic = monotonic

        self._lock = threading.Lock()
        self._chains: Dict[str, List] = {d: [0, 0, CHAIN_GENESIS] for d in DIRECTIONS}
        self._seq = 0
        self._closed = False
        self._pending_events = 0
        self._pending_bytes = 0
        self._last_checkpoint = monotonic()
        self._retry_at = 0.0

    @classmethod
    def for_node(cls, token: str, plane: str, coverage: str, **kwargs) -> Optional["ReceiptChain"]:
        """A chain signed with this node's identity key, or None if it has none."""
        signer, peer_id = node_signer(), node_peer_id()
        if signer is None or not peer_id:
            return None
        every_bytes, every_seconds = checkpoint_intervals()
        return cls(token, plane, coverage, signer=signer, peer_id=peer_id,
                   every_bytes=every_bytes, every_seconds=every_seconds, **kwargs)

    def record(self, direction: str, payload: bytes, length: Optional[int] = None) -> None:
        """Add one event to the chain of ``direction``. Hashing is outside the lock."""
        digest = payload_digest(payload)
        length = len(payload) if length is None else int(length)
        with self._lock:
            if self._closed:
                return
            chain = self._chains[direction]
            chain[0] += 1
            chain[1] += length
            chain[2] = chain_link(chain[2], chain[0], direction, length, digest)
            self._pending_events += 1
            self._pending_bytes += length

    def due(self) -> bool:
        with self._lock:
            if self._closed or not self._pending_events:
                return False
            now = self._monotonic()
            if now < self._retry_at:
                return False
            return self._pending_bytes >= self._every_bytes or \
                now - self._last_checkpoint >= self._every_seconds

    def _content(self, seq: int, final: bool, mu_charged: Optional[int]):
        into = event_chain(*self._chains[DIRECTION_IN])
        out = event_chain(*self._chains[DIRECTION_OUT])
        common = dict(ts=int(self._clock()), execution_name=as_hash(self.name),
                      session=self.session, seq=seq, close=final,
                      into_instance=into, from_instance=out)
        if self.plane == PLANE_TUNNEL:
            content = celaut_pb2.TunnelCheckpoint(port=self.port, **common)
            content.mu_charged.n = str(int(mu_charged or 0))
            return content
        return observe_pb2.ObserveCheckpoint(
            coverage=self.coverage, capture_mode=self.capture_mode,
            degraded_reason=self.degraded_reason, **common)

    def checkpoint(self, *, mu_charged: Optional[int] = None,
                   final: bool = False) -> Optional[celaut_pb2.Signed]:
        """The next signed checkpoint, or the last one with ``final``.

        None once closed, or when the signer fails: then nothing changes. The signature
        is made under the lock, so the counters that it covers are the ones that it
        resets.
        """
        with self._lock:
            if self._closed:
                return None
            content = self._content(self._seq + 1, final, mu_charged)
            try:
                signed = self._signer(content)
                if signed is None:
                    raise ValueError("no identity key")
            except Exception as e:
                self._retry_at = self._monotonic() + self._every_seconds
                from src.utils.logger import LOGGER
                LOGGER(f"[receipts] Cannot sign checkpoint {content.seq} of stream "
                       f"{self.session.hex()}: {e}. The stream goes on with no receipt.")
                return None
            self._seq += 1
            self._closed = final
            self._pending_events = self._pending_bytes = 0
            self._last_checkpoint = self._monotonic()
        return signed


# ---------------------------------------------------------------------------------
# Reading and verification
# ---------------------------------------------------------------------------------

class Receipt(NamedTuple):
    """What a reader takes from a receipt, before or after it checks it.

    ``kind`` is :data:`KIND_START`, :data:`KIND_CHECKPOINT` or :data:`KIND_CLOSE`.
    ``plane`` is empty for a start. Hashes are lowercase hex (empty when the hash is not
    Blake2b-256), and amounts are integers.
    """
    signed: celaut_pb2.Signed
    type_name: str
    content: object
    peer_id: str
    kind: str
    plane: str
    execution_name: str
    ts: int
    session: str
    seq: int
    port: int
    in_events: int
    in_bytes: int
    in_head: str
    out_events: int
    out_bytes: int
    out_head: str
    mu_charged: int
    coverage: str
    capture_mode: str
    degraded_reason: str


def _type_of(body: celaut_pb2.Signed.Body, bibliography) -> Optional[str]:
    from src.identity import schemas
    for type_name in _CLASSES:
        if schemas.is_schema_of(body.context, type_name, bibliography):
            return type_name
    return None


def _int(text: str) -> int:
    """The integer of an ``Amount.n`` of a receipt, by the one rule of ``integer_text``,
    and -1 when the text is not an integer."""
    value = integer_of(text)
    return -1 if value is None else value


def read(receipt: celaut_pb2.Signed) -> Optional[Receipt]:
    """The fields of ``receipt``, with no check of the signature. None if it is not a
    receipt: the body does not parse, or its context is not the schema of one of the
    three receipts that this node knows."""
    if isinstance(receipt, ReceivedSigned):
        parsed = receipt.parsed()
        if parsed is None:
            return None
        body, bibliography = parsed.body, parsed.bibliography
    else:
        try:
            body = celaut_pb2.Signed.Body.FromString(bytes(receipt.body))
        except Exception:
            return None
        bibliography = body.bibliography
    type_name = _type_of(body, bibliography)
    if type_name is None:
        return None
    try:
        c = _CLASSES[type_name].FromString(body.content)
    except Exception:
        return None
    signer = bytes(body.signer).hex()
    if type_name == START_TYPE:
        return Receipt(receipt, type_name, c, signer, KIND_START, "",
                       hash_hex(c.execution_name), int(c.ts), "", 0, 0,
                       0, 0, "", 0, 0, "", 0, "", "", "")
    tunnel = type_name == TUNNEL_TYPE
    return Receipt(
        receipt, type_name, c, signer, KIND_CLOSE if c.close else KIND_CHECKPOINT,
        PLANE_TUNNEL if tunnel else PLANE_OBSERVE,
        hash_hex(c.execution_name), int(c.ts), bytes(c.session).hex(), int(c.seq),
        int(c.port) if tunnel else 0,
        int(c.into_instance.events), int(c.into_instance.bytes),
        hash_hex(c.into_instance.head) if c.HasField("into_instance") else "",
        int(c.from_instance.events), int(c.from_instance.bytes),
        hash_hex(c.from_instance.head) if c.HasField("from_instance") else "",
        _int(c.mu_charged.n) if tunnel else 0,
        COVERAGE_CLIENT_TUNNEL if tunnel else c.coverage,
        "" if tunnel else c.capture_mode, "" if tunnel else c.degraded_reason,
    )


def _shape(r: Receipt) -> List[str]:
    found: List[str] = []
    c = r.content
    if not r.execution_name:
        found.append("execution_name is not a Blake2b-256 hash")
    if r.kind == KIND_START:
        if not bytes(c.service_id.type) or not bytes(c.service_id.value):
            found.append("a start receipt needs service_id")
        if not hash_hex(c.envs_digest):
            found.append("envs_digest is not a Blake2b-256 hash")
        if not c.initial_mu.n or _int(c.initial_mu.n) < 0:
            found.append("initial_mu is not a decimal amount of 0 or more")
        return found
    if len(bytes(c.session)) != SESSION_BYTES:
        found.append(f"session is not {SESSION_BYTES} bytes")
    if r.seq < 1:
        found.append("seq is not 1 or more")
    if not r.in_head or not r.out_head:
        found.append("a checkpoint needs the head of each chain, as Blake2b-256 hashes")
    if r.plane == PLANE_TUNNEL:
        if not r.port:
            found.append("a tunnel checkpoint needs its port")
        if not c.mu_charged.n or r.mu_charged < 0:
            found.append("mu_charged is not a decimal amount of 0 or more")
    else:
        if r.coverage not in PLANE_COVERAGES[PLANE_OBSERVE]:
            found.append(f"coverage {r.coverage!r} is not one of "
                         f"{', '.join(PLANE_COVERAGES[PLANE_OBSERVE])}")
        if not r.capture_mode:
            found.append("an observe checkpoint needs capture_mode")
        elif r.coverage == COVERAGE_TAP and r.capture_mode != "pcap":
            found.append(f"coverage {COVERAGE_TAP} needs capture_mode pcap")
    return found


def problems(receipt: celaut_pb2.Signed, *, peer_id: Optional[str] = None,
             token: Optional[str] = None,
             instance_ref: Optional[str] = None) -> List[str]:
    """Why ``receipt`` is not a valid receipt; an empty list when it is.

    ``peer_id``, if given, is the node that the receipt must be from. ``token``, if given,
    is the token that the client holds: the name must be the one that it gives.
    ``instance_ref``, if given, is the descendant of a descendant ``TunnelRequest``
    (:func:`execution_name_by_ref`, #631).
    """
    r = read(receipt)
    if r is None:
        return ["not a Signed StartReceipt, TunnelCheckpoint or ObserveCheckpoint"]
    found = _shape(r)
    if not signed_mod.verify(receipt):
        found.append("the signature does not verify")
    if peer_id is not None and r.peer_id != normalize_public_key_hex(peer_id):
        found.append("the signer is not the expected node")
    if token is not None and not found:
        if r.execution_name != execution_name(token, r.peer_id):
            found.append("execution_name is not the name of this token on this node")
    if instance_ref is not None and not found:
        if r.execution_name != execution_name_by_ref(instance_ref, r.peer_id):
            found.append("execution_name is not the name of this instance_ref on this node")
    return found


def verify(receipt: celaut_pb2.Signed, *, peer_id: Optional[str] = None,
           token: Optional[str] = None, instance_ref: Optional[str] = None) -> bool:
    return not problems(receipt, peer_id=peer_id, token=token, instance_ref=instance_ref)


def envs_match(receipt: celaut_pb2.Signed, envs: Mapping[str, bytes], salt: bytes,
               origins: Optional[Mapping[str, str]] = None) -> bool:
    """Whether ``envs`` is the map that the start receipt names, with the salt of the
    start (``ServiceInstance.envs_salt``). A salt of another length than
    :data:`ENVS_SALT_BYTES` never matches. This only compares the digest: check the
    signature with :func:`verify`."""
    r = read(receipt)
    if r is None or r.kind != KIND_START or len(bytes(salt)) != ENVS_SALT_BYTES:
        return False
    try:
        return envs_digest(envs, bytes(salt), origins) == hash_hex(r.content.envs_digest)
    except ValueError:  # an unknown origin
        return False


def check_sequence(receipts: Iterable[celaut_pb2.Signed], *,
                   peer_id: Optional[str] = None, token: Optional[str] = None) -> Dict:
    """Check a set of receipts of one execution, as a client holds them.

    Returns a report: each receipt's problems, then across them:

    * ``contradictions``: two valid receipts for the same thing (the start of a name,
      or one ``seq`` of one stream) with different content. Signed by one key, this is
      the node proving that it lies, and needs nothing else.
    * ``errors``: a valid set cannot have them -- receipts of different nodes or
      names, a counter or the charge going down, a checkpoint after the close.
    * ``gaps``: a missing seq. Not an error, but the highest seq is what a dispute reads.
    * ``streams``: per stream, the last seq and whether a close was seen.
    """
    receipts = list(receipts)
    report: Dict = {"receipts": [], "contradictions": [], "errors": [], "gaps": [],
                    "streams": {}, "valid": True}
    valid: List[Receipt] = []
    for index, receipt in enumerate(receipts):
        found = problems(receipt, peer_id=peer_id, token=token)
        r = read(receipt)
        report["receipts"].append({
            "index": index, "kind": r.kind if r else "", "seq": r.seq if r else 0,
            "session": r.session if r else "", "valid": not found, "problems": found,
        })
        if not found:
            valid.append(r)
    if len({r.peer_id for r in valid}) > 1:
        report["errors"].append("the receipts are signed by more than one node")
    if len({r.execution_name for r in valid}) > 1:
        report["errors"].append("the receipts name more than one execution")
    seen: Dict[Tuple, str] = {}
    for r in valid:
        key = (r.peer_id, r.execution_name, r.kind == KIND_START, r.session, r.seq)
        digest = receipt_digest(r.signed)
        if key in seen and seen[key] != digest:
            report["contradictions"].append({
                "execution_name": r.execution_name, "session": r.session,
                "seq": r.seq, "kind": r.kind,
                "digests": sorted({seen[key], digest}),
            })
        seen.setdefault(key, digest)
    sessions: Dict[str, List[Receipt]] = {}
    for r in valid:
        if r.kind != KIND_START:
            sessions.setdefault(r.session, []).append(r)
    for session, items in sessions.items():
        items.sort(key=lambda r: r.seq)
        closes = [r for r in items if r.kind == KIND_CLOSE]
        last_seq = items[-1].seq
        if closes and closes[0].seq != last_seq:
            report["errors"].append(f"stream {session}: a checkpoint after its close")
        if len({(r.plane, r.port, r.coverage) for r in items}) > 1:
            report["errors"].append(f"stream {session}: plane, port or coverage changes")
        expected = 1
        previous = None
        for r in items:
            if r.seq > expected:
                report["gaps"].append({"session": session, "from": expected, "to": r.seq - 1})
            expected = r.seq + 1
            if previous is not None and previous.seq != r.seq:
                counters = ("in_events", "in_bytes", "out_events", "out_bytes")
                if any(getattr(r, c) < getattr(previous, c) for c in counters):
                    report["errors"].append(
                        f"stream {session}: a counter goes down at seq {r.seq}")
                if r.mu_charged < previous.mu_charged:
                    report["errors"].append(
                        f"stream {session}: the charge goes down at seq {r.seq}")
                if (r.in_events == previous.in_events and r.in_head != previous.in_head) or \
                        (r.out_events == previous.out_events and r.out_head != previous.out_head):
                    report["errors"].append(
                        f"stream {session}: a head changes with no new event at seq {r.seq}")
            previous = r
        last = items[-1]
        report["streams"][session] = {
            "plane": last.plane, "port": last.port, "coverage": last.coverage,
            "last_seq": last_seq, "closed": bool(closes),
            "in_events": last.in_events, "in_bytes": last.in_bytes,
            "out_events": last.out_events, "out_bytes": last.out_bytes,
            "mu_charged": str(last.mu_charged),
        }
    report["valid"] = bool(receipts) and all(e["valid"] for e in report["receipts"]) \
        and not report["errors"] and not report["contradictions"]
    return report


# ---------------------------------------------------------------------------------
# JSON, for files a client keeps and the CLI reads
# ---------------------------------------------------------------------------------

def to_json_dict(receipt: celaut_pb2.Signed) -> Dict:
    """The proto3 JSON mapping of the ``Signed`` (bytes in base64), which any protobuf
    library reads back. The signed bytes stay as they came."""
    from google.protobuf import json_format
    return json_format.MessageToDict(receipt, preserving_proto_field_name=True)


def from_json_dict(document: Dict) -> celaut_pb2.Signed:
    from google.protobuf import json_format
    return json_format.ParseDict(document, celaut_pb2.Signed())


def content_json(receipt: celaut_pb2.Signed) -> Optional[Dict]:
    """The content of ``receipt`` as proto3 JSON, for a reader. None if not a receipt."""
    from google.protobuf import json_format
    r = read(receipt)
    if r is None:
        return None
    return {"type": r.type_name, "signer": r.peer_id,
            "content": json_format.MessageToDict(r.content, preserving_proto_field_name=True)}
