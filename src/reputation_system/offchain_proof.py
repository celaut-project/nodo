"""The off-chain reputation proof of a node (#652, #699).

A ``ReputationProof`` holds the same opinions as a reputation proof on a ledger
(``docs/ERGO.md``). The node signs it in a ``Signed`` envelope with its identity key: the
signer is the publisher, and its ``peer_id`` is the id of the proof. Nobody pays for it, so
it has no weight by itself: a receiver weighs each publisher by its own experience of it
(``offchain_credit``). Nothing joins it to a proof on a ledger (REASON 6.8).

The opinions of this node are:

* one score for each peer: ``amount`` is ``|r|``, the event log of this node for that
  peer (``interface.compute_reputation``), and ``positive`` is ``r >= 0``;
* one report for each fault that this node scored in a statement of a peer, or that it
  holds the evidence of: the type ``celaut-node-fault``, ``amount`` 1, and ``content`` a
  serialized ``FaultEvidence``. Its reason is the full descriptor of the reason. Its
  evidence is the ``Signed`` messages of the accused that this node kept, or none. The
  score already counts the fault.

The type of each opinion is the descriptor ``opinion_types/celaut-node`` or
``opinion_types/celaut-node-fault`` (tags and formal), and the object is the bytes of the
public key of the subject. A reader compares the type by the structure of its formal
(``descriptor_file.equal``, against the bibliography of the ``Signed``), and the object by
its bytes.

The proof also holds a proof of work (#677): ``pow_nonce``, which the signature covers.
The work is the number of leading zero bits of a hash of the signed bytes (the
``Signed.body``, :func:`work_digest`). A receiver refuses a proof with fewer bits than
``reputation.MIN_OFFCHAIN_POW_BITS``, and weighs the others by ``pow_factor``. A node looks
for a nonce only when ``TARGET_OFFCHAIN_POW_BITS`` is above 0.
"""
import hashlib
import threading
import time
import functools
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from google.protobuf.message import DecodeError

from protos import celaut_pb2
from src.identity import signed as signed_mod
from src.identity.node_identity import get_node_public_key_hex
from src.reputation_system import fault_proofs
from src.reputation_system.contracts.ergo import opinion_types
from src.utils import logger as log
from src.utils import descriptor_file, formal_parts
from src.utils.config import ConfigManager
from src.utils.formal_parts import FormalPartsError
from src.utils.short_key import short_key
from src.utils.formal_parts import parts_of
from src.utils.received_signed import ReceivedSigned

env_manager = ConfigManager()

# The type of an opinion about a node: the descriptor ``opinion_types/celaut-node``.
NODE_TYPE = opinion_types.CELAUT_NODE

# The type of a fault report: the descriptor ``opinion_types/celaut-node-fault``.
FAULT_TYPE = opinion_types.CELAUT_NODE_FAULT

# The types of an opinion about a pair of descriptors (#758).
SYNONYM_TYPE = opinion_types.DESCRIPTOR_SYNONYM
SUBSET_TYPE = opinion_types.DESCRIPTOR_SUBSET

# The most fault reports of one received proof that this node checks. It does not check
# the others: a check costs work, and a proof can hold up to ``MAX_OPINIONS``.
MAX_EVIDENCES_CHECKED = 64

# The most opinions that a received proof may hold. More is refused, not cut: a cut
# proof does not verify.
MAX_OPINIONS = 4096

# The ledger tag of an opinion that comes from an off-chain proof, in reports.
OFFCHAIN_LEDGER = "offchain"

# How long the proof of this node is kept before it is built again.
OWN_PROOF_SECONDS = 300


def node_type() -> celaut_pb2.Descriptor:
    """The descriptor of the type of an opinion about a node, read from its file."""
    return opinion_types.descriptor_of(NODE_TYPE)


def fault_type() -> celaut_pb2.Descriptor:
    """The descriptor of the type of a fault report, read from its file."""
    return opinion_types.descriptor_of(FAULT_TYPE)


def _setting(key: str, default):
    value = env_manager.get(f"reputation.{key}", default)
    return default if value is None else value


# The default size limit of one received proof: 16 MiB. It was 1 MiB when a formal was a
# list of ids. Now the bibliography of the Signed holds each descriptor that the proof
# names, with its documents (REASON 2.9 and 2.10). The closure of one fault reason is up
# to 2.4 MB, so a proof with one fault report did not fit in 1 MiB. A proof of scores only
# is about 170 KB. The limit stays a guard against a hostile peer, and it is set in
# ``reputation.MAX_OFFCHAIN_PROOF_BYTES``.
DEFAULT_MAX_PROOF_BYTES = 16 * 1024 * 1024


def max_proof_bytes() -> int:
    try:
        return max(0, int(_setting("MAX_OFFCHAIN_PROOF_BYTES", DEFAULT_MAX_PROOF_BYTES)))
    except (TypeError, ValueError):
        return DEFAULT_MAX_PROOF_BYTES


def publish_fault_evidence() -> bool:
    """``reputation.PUBLISH_FAULT_EVIDENCE``: whether the proof holds the messages that
    show a fault that this node found itself. The pages show the accounts of this node."""
    return bool(_setting("PUBLISH_FAULT_EVIDENCE", True))


def max_fault_reports() -> int:
    try:
        return max(0, int(_setting("MAX_FAULT_REPORTS", 64)))
    except (TypeError, ValueError):
        return 64


def max_proof_age_seconds() -> int:
    """The oldest a kept proof may be (``reputation.MAX_OFFCHAIN_PROOF_AGE_DAYS``), in
    seconds. 0 is no limit."""
    try:
        return max(0, int(float(_setting("MAX_OFFCHAIN_PROOF_AGE_DAYS", 30)) * 86400))
    except (TypeError, ValueError, OverflowError):
        return 30 * 86400


def max_proofs() -> int:
    try:
        return max(0, int(_setting("MAX_OFFCHAIN_PROOFS_PER_RESPONSE", 25)))
    except (TypeError, ValueError):
        return 25


def share_proofs() -> bool:
    return bool(_setting("SHARE_OFFCHAIN_PROOFS", True))


# -- The Signed envelope ----------------------------------------------------------------


class Kept:
    """A ``Signed`` ``ReputationProof``: its publisher (the signer), its date and its
    opinions. ``signed`` is the message as it came, and a node passes it on with no
    change (``Signed.body``).

    ``bibliography`` is the bibliography of the ``Signed``: the references of the
    descriptors in ``proof`` (the types, and the reasons inside the content of a fault
    report) index it. ``None`` says that ``proof`` is in catalog form.
    """

    __slots__ = ("publisher", "ts", "proof", "signed", "bibliography", "_types")

    def __init__(self, publisher: str, proof: celaut_pb2.ReputationProof,
                 signed: celaut_pb2.Signed, bibliography: Optional[Sequence] = None):
        self.publisher = publisher
        self.proof = proof
        self.ts = int(proof.ts)
        self.signed = signed
        self.bibliography = bibliography
        self._types: Dict[bytes, Optional[str]] = {}

    @property
    def opinions(self):
        return self.proof.opinions

    def type_name(self, opinion) -> Optional[str]:
        """The name of the known type that the type of ``opinion`` is equal to, else None
        (see :func:`type_name_of`). Each distinct formal is compared one time."""
        key = descriptor_file.formal_key(opinion.type)
        if key not in self._types:
            self._types[key] = type_name_of(opinion.type, self.bibliography)
        return self._types[key]


@functools.lru_cache(maxsize=None)
def _known_type(type_name: str) -> celaut_pb2.Descriptor:
    """The descriptor of ``type_name``, for reading only (do not change it)."""
    return opinion_types.descriptor_of(type_name)


def type_name_of(descriptor: celaut_pb2.Descriptor, bibliography=None) -> Optional[str]:
    """``NODE_TYPE``, ``FAULT_TYPE``, ``SYNONYM_TYPE`` or ``SUBSET_TYPE`` when ``descriptor``
    is equal to that type by structure, else None. ``bibliography`` is the one of the artifact that holds the
    descriptor, and ``None`` says that the descriptor is in catalog form. A descriptor
    with no formal, or with a bibliography that breaks a rule, is of no type."""
    if not len(parts_of(descriptor)):
        return None
    for name in (NODE_TYPE, FAULT_TYPE, SYNONYM_TYPE, SUBSET_TYPE):
        try:
            if descriptor_file.equal(_known_type(name), None, descriptor, bibliography):
                return name
        except FormalPartsError:
            return None
    return None


def read(data, verify: bool = True) -> Optional[Kept]:
    """``data`` (a ``Signed``, its bytes or a ``received_signed.ReceivedSigned``) as a
    :class:`Kept`, or None. The big texts of a ``ReceivedSigned`` stay in its file.

    With ``verify`` the signature, the scheme and the context are checked
    (``signed.open_signed``). Without it the bytes are only parsed: for a proof that this
    node verified when it kept it.
    """
    try:
        signed = data if isinstance(data, (celaut_pb2.Signed, ReceivedSigned)) else \
            celaut_pb2.Signed.FromString(bytes(data))
    except Exception:
        return None
    if verify:
        opened = signed_mod.open_signed(signed, celaut_pb2.ReputationProof)
        if opened is None:
            return None
        # A ReceivedSigned has no body here: its bibliography is in ``parsed``.
        bibliography = signed.parsed().bibliography if opened.body is None \
            else list(opened.body.bibliography)
        return Kept(opened.signer_hex, opened.content, signed, bibliography)
    try:
        if isinstance(signed, ReceivedSigned):
            parsed = signed.parsed()
            body, bibliography = parsed.body, parsed.bibliography
        else:
            body = celaut_pb2.Signed.Body.FromString(signed.body)
            bibliography = list(body.bibliography)
        proof = celaut_pb2.ReputationProof.FromString(body.content)
    except Exception:
        return None
    return Kept(bytes(body.signer).hex(), proof, signed, bibliography)


def _body_bytes(data) -> bytes:
    if isinstance(data, Kept):
        return bytes(data.signed.body)
    if isinstance(data, celaut_pb2.Signed):
        return bytes(data.body)
    return bytes(data)


# -- Proof of work (#677) -----------------------------------------------------------------

# A node does not look for more zero bits than this: 2^32 hashes is hours of work.
MAX_POW_BITS = 32


def zero_bits(raw: bytes) -> int:
    """The number of leading zero bits of ``raw``."""
    value = int.from_bytes(raw, "big")
    return len(raw) * 8 - value.bit_length()


def work_digest(body: bytes) -> bytes:
    """The hash of the signed bytes whose leading zero bits are the work of a proof.

    ``ReputationProof.pow_nonce`` says that the ``celaut-gateway`` layer gives the hash.
    The key ``reputation_proof.pow`` of that layer names the descriptor
    ``proof_of_work/leading-zero-bits``: blake2b-256 (by its type) of the exact bytes of
    ``Signed.body``, and the zero bits from the most significant bit of the first byte.
    """
    return _work_hasher(bytes(body)).digest()


def _work_hasher(data: bytes):
    """The hash object of :func:`work_digest`, after ``data``."""
    return hashlib.blake2b(data, digest_size=32)


def pow_bits(data) -> int:
    """The work of a proof (a :class:`Kept`, a ``Signed`` or the bytes of a body): the
    leading zero bits of :func:`work_digest` of the signed bytes."""
    try:
        signed = data.signed if isinstance(data, Kept) else data
        if isinstance(signed, ReceivedSigned):
            work = _work_hasher(b"")
            for piece in signed.body_chunks():
                work.update(piece)
            return zero_bits(work.digest())
        return zero_bits(work_digest(_body_bytes(data)))
    except Exception:
        return 0


def _pow_int(key: str, default: int) -> int:
    try:
        return max(0, min(MAX_POW_BITS, int(_setting(key, default))))
    except (TypeError, ValueError, OverflowError):
        return default


def min_pow_bits() -> int:
    """``reputation.MIN_OFFCHAIN_POW_BITS``: a proof with fewer bits is refused and
    dropped. 0 keeps every proof."""
    return _pow_int("MIN_OFFCHAIN_POW_BITS", 0)


def target_pow_bits() -> int:
    """``reputation.TARGET_OFFCHAIN_POW_BITS``: the bits that give a proof its whole voice.
    0 switches the weight by work off, and this node looks for no nonce."""
    return _pow_int("TARGET_OFFCHAIN_POW_BITS", 0)


def pow_factor(bits: int) -> float:
    """The factor of the voice of a proof with ``bits`` of work: ``min(1, 2^(bits -
    target))``. 1 when the weight by work is off (``target`` 0)."""
    target = target_pow_bits()
    if target <= 0:
        return 1.0
    return min(1.0, 2.0 ** (int(bits) - target))


def mine(body: celaut_pb2.Signed.Body, proof: celaut_pb2.ReputationProof, bits: int,
         stop: Optional[threading.Event] = None, start: int = 0) -> Optional[bytes]:
    """The bytes of ``body`` with a ``pow_nonce`` in ``proof`` that gives at least ``bits``
    of work, or None if ``stop`` was set first. The signature covers the nonce: sign
    the result (``signed.sign_body``). The content of ``body`` changes.

    Only ``content`` changes with the nonce. Thus no try serializes the other fields again:
    and each try hashes the fields before the content, the content and the fields after it.
    A try makes no copy of the bibliography, and it does not write in ``body``: protobuf
    does not release the memory of an old value of a field while the message lives.
    """
    body.ClearField("content")
    head = celaut_pb2.Signed.Body(signer=body.signer)
    for name in ("context", "scheme"):
        if body.HasField(name):
            getattr(head, name).CopyFrom(getattr(body, name))
    head = head.SerializeToString()
    rest = body.SerializeToString()
    if not rest.startswith(head):
        raise ValueError("The content is not after the signer and the scheme in the body.")
    before, after = _work_hasher(head), memoryview(rest)[len(head):]
    nonce = int(start)
    while True:
        proof.pow_nonce = nonce
        content = proof.SerializeToString()
        work = before.copy()
        work.update(celaut_pb2.Signed.Body(content=content).SerializeToString())
        work.update(after)
        if zero_bits(work.digest()) >= bits:
            break
        nonce += 1
        if stop is not None and nonce % 4096 == 0 and stop.is_set():
            return None
    after.release()
    del rest
    body.content = content
    return body.SerializeToString()


def _nested_messages(wire: celaut_pb2.ReputationProof) -> List[tuple]:
    """``(opinion, field, message)`` for each field of bytes of an opinion of ``wire`` that
    is a message with descriptors: the ``FaultEvidence`` of a fault report, the
    ``DescriptorPair`` of a claim, and the ``DescriptorDerivation`` of a synonym."""
    out = []
    for opinion in wire.opinions:
        name = type_name_of(opinion.type)
        fields = []
        if name == FAULT_TYPE:
            fields.append(("content", celaut_pb2.FaultEvidence))
        if name in (SYNONYM_TYPE, SUBSET_TYPE):
            fields.append(("object", celaut_pb2.DescriptorPair))
        if name == SYNONYM_TYPE:
            fields.append(("content", celaut_pb2.DescriptorDerivation))
        for field, cls in fields:
            data = bytes(getattr(opinion, field))
            if not data:
                continue
            try:
                out.append((opinion, field, cls.FromString(data)))
            except DecodeError:
                continue
    return out


def _wire_body(proof: celaut_pb2.ReputationProof):
    """``(body, wire)`` for ``proof``, or None with no identity key.

    ``proof`` is in catalog form. ``wire`` is a copy of it whose descriptors have the
    references of the bibliography of ``body``: the types of the opinions, and the
    descriptors that are inside bytes (:func:`_nested_messages`). This function reads
    those bytes, writes the references into them, and serializes them again. Bytes that do
    not parse stay as they are. ``proof`` does not change.
    """
    from src.identity import node_identity, schemas

    hex_key = node_identity.get_node_public_key_hex()
    if not hex_key or not node_identity.get_identity_mnemonic():
        return None
    wire = celaut_pb2.ReputationProof()
    wire.CopyFrom(proof)
    nested = _nested_messages(wire)
    body = celaut_pb2.Signed.Body(
        context=schemas.of_message(wire), signer=bytes.fromhex(hex_key),
        scheme=signed_mod.signature_scheme(bytes.fromhex(hex_key)))
    try:
        extras = schemas.documents(wire.DESCRIPTOR.full_name)
    except KeyError:
        extras = []
    body.bibliography.extend(signed_mod.signed_bibliography(
        [body, wire] + [message for _, _, message in nested], extras))
    for opinion, field, message in nested:
        setattr(opinion, field, message.SerializeToString(deterministic=True))
    body.content = wire.SerializeToString()
    return body, wire


def sign(proof: celaut_pb2.ReputationProof, bits: int = 0,
         stop: Optional[threading.Event] = None) -> Optional[Kept]:
    """``proof`` in a ``Signed`` by this node, with at least ``bits`` of work. None with no
    identity key, or if ``stop`` was set first. ``proof`` is in catalog form. The
    :class:`Kept` that it gives holds the proof as it is in the ``Signed``, with the
    references of the bibliography of the ``Signed``."""
    built = _wire_body(proof)
    if built is None:
        return None
    body, wire = built
    raw = mine(body, wire, bits, stop=stop) if bits else body.SerializeToString()
    if raw is None:
        return None
    envelope = signed_mod.sign_body(raw)
    if envelope is None:
        return None
    return Kept(bytes(body.signer).hex(), wire, envelope, list(body.bibliography))


def verify(data) -> bool:
    """Whether ``data`` is a ``Signed`` ``ReputationProof`` that verifies."""
    return read(data, verify=True) is not None


# -- The opinions of this node --------------------------------------------------------------

def _at_place(full: celaut_pb2.Descriptor) -> celaut_pb2.Descriptor:
    """A type as a place holds it (the bibliography of the Signed holds what its parts
    name, REASON 2.9)."""
    return celaut_pb2.Descriptor(parts=parts_of(full))


def _node_type_at_place() -> celaut_pb2.Descriptor:
    return _at_place(node_type())


def _fault_type_at_place() -> celaut_pb2.Descriptor:
    return _at_place(fault_type())


def _object(peer_id: str, type_name: str = opinion_types.CELAUT_NODE) -> bytes:
    """The object of an opinion about a node: the bytes of its public key."""
    return opinion_types.object_to_bytes(type_name, peer_id)


def _score_opinions(sql, exclude: str) -> List[celaut_pb2.ReputationOpinion]:
    from src.reputation_system.interface import compute_reputation

    opinions = []
    for peer_id in sorted(sql.get_peers_id()):
        if not peer_id or peer_id == exclude:
            continue
        score = int(compute_reputation(peer_id))
        if score == 0:
            continue
        try:
            subject = _object(peer_id)
        except ValueError:
            continue
        opinions.append(celaut_pb2.ReputationOpinion(
            type=_node_type_at_place(), object=subject, amount=abs(score),
            positive=score > 0))
    return opinions


def _fault_content(reason: celaut_pb2.Descriptor, messages=()) -> bytes:
    """The content of a fault report: a serialized ``FaultEvidence`` with the descriptor
    of the reason and the ``Signed`` messages of the accused, or none."""
    return celaut_pb2.FaultEvidence(
        reason=reason, evidence=list(messages)).SerializeToString(deterministic=True)


def _fault_opinion(accused: bytes, content: bytes) -> celaut_pb2.ReputationOpinion:
    return celaut_pb2.ReputationOpinion(
        type=_fault_type_at_place(), object=accused, amount=1, positive=False,
        content=content)


def _varint_size(number: int) -> int:
    size = 1
    while number >= 0x80:
        number >>= 7
        size += 1
    return size


# Spare bytes for what grows after the measure of the envelope: the nonce of the work
# (up to 10 bytes) and the length fields of the nested messages.
ENVELOPE_MARGIN = 64


def _signed_size(proof: celaut_pb2.ReputationProof) -> Optional[int]:
    """The bytes of ``proof`` in its ``Signed`` (the size that a peer checks), or None
    with no identity key."""
    kept = sign(proof)
    return None if kept is None else kept.signed.ByteSize()


def _key_seq(row) -> int:
    """The seq of the key of a fault row: 0 for a reason where the fault is the account."""
    return 0 if row["reason"] in fault_proofs.ACCOUNT_LEVEL else int(row["seq"])


def _fault_opinions(sql, exclude: str,
                    room: Optional[int] = None) -> List[celaut_pb2.ReputationOpinion]:
    """:func:`_fault_opinions_and_cut`, with the log of a cut. For a caller that has no
    other check of the size."""
    opinions, full = _fault_opinions_and_cut(sql, exclude, room)
    if full:
        log.LOGGER(f"[REPUTATION] The proof of this node would be over {max_proof_bytes()} "
                   f"bytes, the size that peers accept. {len(opinions)} fault reports are in "
                   f"it, and the older ones are left out. The scores are all in it.")
    return opinions


def _fault_opinions_and_cut(sql, exclude: str, room: Optional[int] = None):
    """The fault reports: an opinion of the type ``celaut-node-fault`` about the node, with
    amount 1 and a ``FaultEvidence`` as content, the newest first, at most
    ``reputation.MAX_FAULT_REPORTS`` in all.

    The reason is the full descriptor of the reason. A fault whose reason has no file in
    ``contract/descriptors/fault_reasons`` is not reported: a reader could not know that
    reason. A reason with a file that this node cannot prove (for example
    ``statement_overcharged``) is reported with no evidence. The evidence holds the ``Signed`` messages that
    this node kept for the fault, or none: a fault that this node scored with no proof,
    and a fault that it found itself while ``reputation.PUBLISH_FAULT_EVIDENCE`` is false,
    go with none. A report with the same content is written once.

    ``room`` is the number of bytes that the reports may use. The first report that does
    not fit stops the list: the older reports are left out. With None the size has no limit.
    The result is ``(opinions, cut)``: ``cut`` is true when the list stopped for ``room``.
    ``room`` counts the bytes of the opinions only. The bibliography that the reports add to
    the ``Signed`` is not in it, so the caller checks the real size.
    """
    limit = max_fault_reports()
    seen_faults, seen_content, opinions = set(), set(), []
    used = 0
    full = False

    def add(accused: str, content: bytes) -> None:
        nonlocal used, full
        if full:
            return
        try:
            subject = _object(accused, FAULT_TYPE)
        except ValueError:
            return
        if (subject, content) in seen_content:
            return
        opinion = _fault_opinion(subject, content)
        # The size of the opinion in the proof: its bytes, its tag and its length.
        size = opinion.ByteSize() + 1 + _varint_size(opinion.ByteSize())
        if room is not None and used + size > room:
            full = True
            return
        used += size
        seen_content.add((subject, content))
        opinions.append(opinion)

    for row in sql.get_fault_evidence(limit):
        if len(opinions) >= limit or full:
            break
        key = (row["accused"], row["reason"], row["account_ref"], _key_seq(row))
        if row["accused"] == exclude or key in seen_faults:
            continue
        try:
            evidence = celaut_pb2.FaultEvidence.FromString(bytes(row["evidence"]))
        except Exception:
            continue
        seen_faults.add(key)
        # The pages show the accounts of this node: with the setting off, the fault is
        # reported with no evidence, as a fault that rests on what only this node knows.
        withheld = row.get("source") == "own" and not publish_fault_evidence()
        add(row["accused"], _fault_content(
            evidence.reason, () if withheld else evidence.evidence))
    for row in sql.get_statement_faults(limit):
        if len(opinions) >= limit or full:
            break
        key = (row["peer_id"], row["reason"], row["account_ref"], _key_seq(row))
        if row["peer_id"] == exclude or key in seen_faults \
                or not fault_proofs.has_reason_file(row["reason"]):
            continue
        seen_faults.add(key)
        add(row["peer_id"], _fault_content(fault_proofs.reason_descriptor(row["reason"])))
    return opinions[:limit], full


def own_pow_bits() -> int:
    """The bits that this node looks for in its own proof: the target, and never fewer than
    the minimum that it asks of others. 0 when both are 0: it looks for no nonce."""
    return max(target_pow_bits(), min_pow_bits())


def _unsigned_own_proof() -> celaut_pb2.ReputationProof:
    from src.database.sql_connection import SQLConnection

    sql = SQLConnection()
    me = get_node_public_key_hex() or ""
    proof = celaut_pb2.ReputationProof(ts=int(time.time()))
    proof.opinions.extend(_score_opinions(sql, me))
    score_count = len(proof.opinions)
    # The scores stay whatever the faults are. The reports use what is left under the size
    # that a peer accepts (``receive`` refuses a proof over ``max_proof_bytes``). The
    # envelope of the ``Signed`` is measured here, not guessed.
    scores_size = _signed_size(proof)
    if scores_size is None:
        proof.opinions.extend(_fault_opinions_and_cut(sql, me, room=0)[0])
        return proof
    envelope = scores_size - proof.ByteSize() + ENVELOPE_MARGIN
    room = max_proof_bytes() - envelope - proof.ByteSize()
    reports, cut = _fault_opinions_and_cut(sql, me, room=max(0, room))
    proof.opinions.extend(reports)
    # Check the real size: drop the oldest report while the signed proof is too large. The
    # bibliography of the reports (their reasons) is in the size, and not in ``room``.
    dropped = 0
    while len(proof.opinions) > 0 and _signed_size(proof) > max_proof_bytes():
        if type_name_of(proof.opinions[-1].type) != FAULT_TYPE:
            break
        del proof.opinions[-1]
        dropped += 1
    if cut or dropped:
        log.LOGGER(f"[REPUTATION] The proof of this node would be over {max_proof_bytes()} "
                   f"bytes, the size that peers accept. {len(proof.opinions) - score_count} "
                   f"fault reports are in it, and the older ones are left out. The scores are all in it.")
    return proof


def build_own_proof(mine_bits: Optional[int] = None) -> Optional[Kept]:
    """The Signed proof of this node now, or None with no identity key. With
    ``mine_bits`` above 0 the nonce is looked for here (``own_proof`` does it in a
    thread)."""
    return sign(_unsigned_own_proof(), bits=int(mine_bits or 0))


def _content_key(proof: celaut_pb2.ReputationProof) -> str:
    """What the proof says, with no date and no nonce: two proofs with the same key need no
    new work."""
    digest = hashlib.blake2b(digest_size=16)
    for opinion in proof.opinions:
        digest.update(opinion.SerializeToString(deterministic=True))
        digest.update(b"|")
    return digest.hexdigest()


def _reuse_seconds() -> int:
    """How long a proof that said the same may stay: half of the maximum age, so a peer
    does not drop it, and one day when the age has no limit."""
    age = max_proof_age_seconds()
    return age // 2 if age else 86400


_own_lock = threading.Lock()
_own_cache: Dict[str, object] = {"at": 0.0, "proof": None, "key": None, "stop": None}


def _mine_in_background(unsigned: celaut_pb2.ReputationProof, key: str, bits: int,
                        stop: threading.Event) -> None:
    """Look for the nonce of ``unsigned`` in a thread, sign it, and make it the proof of
    this node when nothing newer took its place."""
    def work():
        try:
            kept = sign(unsigned, bits=bits, stop=stop)
            if kept is None:
                return
            with _own_lock:
                if _own_cache["stop"] is stop and not stop.is_set():
                    _own_cache.update(proof=kept, key=key)
        except Exception as e:
            log.LOGGER(f"Cannot look for the work of the reputation proof: {e}")
    threading.Thread(target=work, name="offchain-pow", daemon=True).start()


def own_proof() -> Optional[Kept]:
    """The proof of this node, built again at most every ``OWN_PROOF_SECONDS``. With work
    to do (``own_pow_bits`` above 0) a proof that says the same as the last one is kept,
    with its nonce, until it is old (``_reuse_seconds``). A proof that changed is mined
    in a thread, and the last proof is given until the new one is ready (#677)."""
    with _own_lock:
        now = time.monotonic()
        cached = _own_cache["proof"]
        if cached is not None and now - float(_own_cache["at"]) < OWN_PROOF_SECONDS:
            return cached
        bits = own_pow_bits()
        try:
            unsigned = _unsigned_own_proof()
        except Exception as e:
            log.LOGGER(f"Cannot build the reputation proof of this node: {e}")
            return cached
        if not bits:
            fresh = sign(unsigned)
            if fresh is None:
                return cached
            _own_cache.update(at=now, proof=fresh, key=None)
            return fresh
        key = _content_key(unsigned)
        if cached is not None and key == _own_cache["key"] \
                and time.time() - cached.ts < _reuse_seconds():
            _own_cache.update(at=now)
            return cached
        previous_stop = _own_cache["stop"]
        if previous_stop is not None:
            previous_stop.set()
        stop = threading.Event()
        if cached is None:
            first = sign(celaut_pb2.ReputationProof.FromString(unsigned.SerializeToString()))
            _own_cache.update(proof=first, key=None)
        _own_cache.update(at=now, stop=stop)
        _mine_in_background(unsigned, key, bits, stop)
        return _own_cache["proof"]


def forget_own_proof() -> None:
    with _own_lock:
        stop = _own_cache["stop"]
        if stop is not None:
            stop.set()
        _own_cache.update(at=0.0, proof=None, key=None, stop=None)


def serve(max_bytes: Optional[int] = None) -> Iterable[celaut_pb2.Signed]:
    """What ``GetReputationProofs`` sends: the Signed proof of this node, then the kept
    proofs of other nodes as they were received, at most
    ``MAX_OFFCHAIN_PROOFS_PER_RESPONSE`` in all, and at most ``max_bytes`` bytes (default
    ``MAX_OFFCHAIN_BYTES_PER_RESPONSE``). The proof of this node always goes first, and a
    proof that does not fit is skipped, not cut. Nothing when ``SHARE_OFFCHAIN_PROOFS``
    is false."""
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import offchain_limits

    if not share_proofs():
        return
    limit = max_proofs()
    if limit <= 0:
        return
    if max_bytes is None:
        max_bytes = offchain_limits.setting("MAX_OFFCHAIN_BYTES_PER_RESPONSE")
    sent = used = 0
    own = own_proof()
    if own is not None:
        yield own.signed
        sent += 1
        used += own.signed.ByteSize()
    if sent >= limit:
        return
    sql = SQLConnection()
    for sample in sql.get_offchain_proof_samples(limit - sent):
        if used + int(sample["size"] or 0) > max_bytes:
            continue
        raw = sql.get_offchain_proof(sample["publisher"])
        if raw is None or used + len(raw) > max_bytes:
            continue
        try:
            signed = celaut_pb2.Signed.FromString(bytes(raw))
        except Exception:
            continue
        used += len(raw)
        yield signed


# The value of ``accused`` when the caller names no accused: the evidence alone decides.
# It is a value of its own, so that None or "" (for example an opinion with no object) can
# never skip the check that the accused is the object of the opinion.
FROM_EVIDENCE = object()


def apply_evidence(evidence: celaut_pb2.FaultEvidence, me: str, known: set,
                   accused=FROM_EVIDENCE, bibliography=None) -> bool:
    """Score the fault that ``evidence`` proves against ``accused``, as a fault that this
    node saw itself (#652), once for each fault.

    ``accused`` is the object of the opinion, as lowercase hex. It must be the key that
    the evidence proves. A value that is None, empty or another key scores nothing.
    A caller that has no opinion leaves ``accused`` out (``FROM_EVIDENCE``): the accused
    is then the key that the evidence proves. Only a fault of a peer of this node counts,
    and never a fault of this node. Each ``Signed`` of the evidence must be signed by the
    accused and by no other key. True only if the fault was scored now. False if nothing was
    scored: when the score fails, or returns None (the peer is gone), the record is deleted,
    so a real fault is never lost. It raises when the score raises, after it deletes the
    record. Never scores a fault that this node scored before, with or without evidence."""
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import interface

    proven = fault_proofs.check(evidence, bibliography)
    if proven is None:
        return False
    canonical = celaut_pb2.FaultEvidence()
    canonical.CopyFrom(evidence)
    canonical.reason.CopyFrom(fault_proofs.reason_descriptor(proven.reason))
    if accused is not FROM_EVIDENCE and (
            not isinstance(accused, str) or not accused or accused.lower() != proven.accused):
        return False
    accused = proven.accused
    if not accused or accused == me or accused not in known:
        return False
    # Evidence that comes after the cut-off of the scheme of the accused, or after its
    # succession, does not exist for this node (#730).
    from src.reputation_system import successions
    if successions.evidence_is_void(accused):
        return False
    sql = SQLConnection()
    # A fault that this node scored itself (``statement_faults``, with no evidence then)
    # is not scored again when the same fault comes with its evidence.
    # For a reason of ``fault_proofs.ACCOUNT_LEVEL`` the seq does not count: the fault is the
    # account. A refused read and the clock (no movement, marked in the database) are another
    # fault. A fault of a window that shows a movement is the same fault.
    scored_here = sql.statement_fault_exists(
        proven.accused, proven.account_ref, proven.reason, proven.seq,
        any_seq=proven.reason in fault_proofs.ACCOUNT_LEVEL,
        movement_only=True)
    if not sql.record_fault_evidence(
            proven.accused, proven.reason, proven.account_ref, proven.key_seq,
            fault_proofs.digest(canonical), canonical.SerializeToString(), "received"):
        return False
    if scored_here:
        return False
    # The record and the score go together. A score that fails leaves no record: a fault
    # that is recorded and not scored would never be scored. The score function returns
    # False when it fails (it logs the error), and None when the peer is not known (not a
    # failure, but nothing was scored). It may also raise.
    try:
        ok = interface.update_peer_reputation(peer_id=accused, amount=proven.penalty,
                                              reason=proven.reason)
    except BaseException:
        sql.forget_received_fault(
            proven.accused, proven.reason, proven.account_ref, proven.key_seq)
        raise
    if ok is None or ok is False:
        # Nothing was scored. The fault must be able to count when it comes again.
        sql.forget_received_fault(
            proven.accused, proven.reason, proven.account_ref, proven.key_seq)
        return False
    log.LOGGER(f"[REPUTATION] A received proof shows that {short_key(accused)} did {proven.reason} "
               f"at movement {proven.seq}: {proven.problem}")
    return True


def apply_fault_report(opinion: celaut_pb2.ReputationOpinion, me: str, known: set,
                       bibliography=None) -> bool:
    """Read an opinion of the type ``celaut-node-fault`` and score its fault
    (:func:`apply_evidence`). The content must be a serialized ``FaultEvidence``: a content
    that does not parse is refused. A report with no evidence has only the word of its
    publisher, and scores nothing. Never raises: a score that fails gives False and leaves
    no record. True if it scored the fault."""
    try:
        evidence = celaut_pb2.FaultEvidence.FromString(bytes(opinion.content))
    except Exception:
        return False
    if not evidence.evidence or not opinion.object:
        return False
    try:
        return apply_evidence(evidence, me, known, accused=bytes(opinion.object).hex(),
                              bibliography=bibliography)
    except Exception as e:
        log.LOGGER(f"Cannot score a fault report: {e}")
        return False


def receive(raw: bytes, known: Optional[set] = None) -> Optional[str]:
    """Take a Signed proof that a peer sent. Returns why it was refused, or None.

    The proof must be at most ``MAX_OFFCHAIN_PROOF_BYTES``, a ``Signed`` that verifies,
    and newer than the kept proof of the same publisher (the signer). It is kept only when
    the publisher is a peer of this node: only a peer can have a weight. The node keeps
    the bytes as they came. It reads the fault reports of the proof in every case
    (:func:`apply_fault_report`): a report that it cannot read does not refuse the proof.
    It reads the claim opinions in every case too (:func:`local_claim_opinions`).
    """
    from src.database.sql_connection import SQLConnection

    if len(raw) > max_proof_bytes():
        return "too large"
    kept = read(raw, verify=False)
    if kept is None:
        return "not readable"
    if len(kept.opinions) > MAX_OPINIONS:
        return "too many opinions"
    if not verify(kept.signed):
        return "not signed by its publisher"
    me = (get_node_public_key_hex() or "").lower()
    if kept.publisher == me:
        return "the proof of this node"
    sql = SQLConnection()
    if known is None:
        known = set(sql.get_peers_id())
    if kept.ts > time.time() + 300:
        return "dated in the future"
    age = max_proof_age_seconds()
    if age and kept.ts < time.time() - age:
        return "too old"
    if pow_bits(kept) < min_pow_bits():
        return "not enough work"
    last = sql.offchain_proof_ts(kept.publisher)
    if last is not None and kept.ts <= last:
        return "not newer than the kept proof"
    # The evidence is checked in every case: valid evidence needs no trust in who sends it.
    checked = 0
    for opinion in kept.opinions:
        if kept.type_name(opinion) != FAULT_TYPE:
            continue
        if checked >= MAX_EVIDENCES_CHECKED:
            break
        checked += 1
        try:
            apply_fault_report(opinion, me, known, kept.bibliography)
        except Exception as e:
            log.LOGGER(f"Cannot check the evidence in the proof of {short_key(kept.publisher)}: {e}")
    # The claims are read in every case, as the fault reports are. The proof of a node that
    # is not a peer is not kept, and its claims must not be lost.
    try:
        claims = local_claim_opinions(kept)
        if claims:
            note_claims(kept, claims)
    except Exception as e:
        log.LOGGER(f"Cannot read the claims in the proof of {short_key(kept.publisher)}: {e}")
    if kept.publisher not in known:
        return None
    sql.store_offchain_proof(kept.publisher, kept.ts, bytes(raw))
    return None


def scores(kept: Kept) -> Dict[str, tuple]:
    """``{subject: (amount, positive)}`` of the score opinions of a proof about nodes,
    without fault reports and without the publisher itself. A subject with more than one
    score keeps the sum of the signed amounts.

    The type is compared by the structure of its formal, and the object by its bytes: the
    bytes of the public key of the subject, whose lowercase hexadecimal is its peer_id.
    """
    out: Dict[str, int] = {}
    publisher = bytes.fromhex(kept.publisher) if kept.publisher else b""
    for opinion in kept.opinions:
        if kept.type_name(opinion) != NODE_TYPE or not opinion.amount:
            continue
        subject = bytes(opinion.object)
        if not subject or subject == publisher:
            continue
        signed = int(opinion.amount) if opinion.positive else -int(opinion.amount)
        out[subject.hex()] = out.get(subject.hex(), 0) + signed
    return {subject: (abs(total), total >= 0) for subject, total in out.items() if total}


class ClaimOpinion(NamedTuple):
    """An opinion about a pair of descriptors (#758), as a reader gets it.

    ``first`` and ``second`` are the local hashes of the two descriptors of the object, in
    the order of the object. For ``SUBSET_TYPE``, ``first`` is the one of the subset. For
    ``SYNONYM_TYPE``, the order has a meaning only for the derivation. ``content`` is the
    derivation (empty for a claim with no derivation).
    """
    type_name: str
    first: str
    second: str
    positive: bool
    amount: int
    content: bytes


def claim_object(data: bytes, bibliography: Sequence,
                 memo: Optional[Dict[int, bytes]] = None) -> Optional[Tuple[str, str]]:
    """The local hashes of the two descriptors of the object ``data`` of a claim, or None
    if it breaks a rule.

    The object is a serialized ``DescriptorPair``. ``bibliography`` is the one of the
    ``Signed`` that holds the opinion, and the caller has checked it
    (``formal_parts.validate``). Each of the two descriptors has a part or more, in normal
    form, with refs in range. The two are not equal by structure. ``memo`` is the one of
    ``formal_parts.local_hash``: use one for one bibliography.
    """
    memo = {} if memo is None else memo
    try:
        pair = celaut_pb2.DescriptorPair.FromString(bytes(data))
        found = []
        for descriptor in (pair.first, pair.second):
            formal_parts.check_descriptor(descriptor, len(bibliography))
            found.append(formal_parts.local_hash(
                descriptor, bibliography, memo=memo, check=False))
    except (DecodeError, FormalPartsError):
        return None
    first, second = found
    return None if first == second else (first, second)


def claim_opinions(kept: Kept) -> List[ClaimOpinion]:
    """The opinions of a proof about a pair of descriptors, with the object read.

    An opinion with an object that breaks a rule is left out, and all of them are if the
    bibliography of the proof breaks a rule. It does not check that a descriptor is a local
    one (see :func:`local_claim_opinions`).
    """
    claims = [(name, opinion) for name, opinion in
              ((kept.type_name(o), o) for o in kept.opinions)
              if name in (SYNONYM_TYPE, SUBSET_TYPE) and opinion.amount]
    if not claims:
        return []
    try:
        formal_parts.validate([], kept.bibliography)
    except FormalPartsError:
        return []
    out: List[ClaimOpinion] = []
    memo: Dict[int, bytes] = {}
    for name, opinion in claims:
        pair = claim_object(opinion.object, kept.bibliography, memo)
        if pair is None:
            continue
        out.append(ClaimOpinion(name, pair[0], pair[1], bool(opinion.positive),
                                int(opinion.amount), bytes(opinion.content)))
    return out


def local_formal_ids() -> set:
    """The local hashes of the descriptors of the local catalogue."""
    return set(descriptor_file.catalogue_hashes())


def local_claim_opinions(kept: Kept, local: Optional[set] = None) -> List[ClaimOpinion]:
    """The claim opinions of a proof that name at least one local descriptor. An opinion
    with none has nothing to say to this node, so it is dropped. ``local`` is the set of
    local hashes; ``None`` reads the catalogue, and only if the proof has an opinion."""
    found = claim_opinions(kept)
    if not found:
        return []
    if local is None:
        local = local_formal_ids()
    return [c for c in found if c.first in local or c.second in local]


def note_claims(kept: Kept, claims: List[ClaimOpinion]) -> None:
    """Verify the derivations in the claims of a proof (``verify_derivation``), whether the
    proof is kept or not. ``claims`` are the claim opinions of the proof.

    Only a positive synonym with a content has a derivation. It needs no trust in the
    publisher. The node checks at most ``MAX_EVIDENCES_CHECKED`` derivations of one proof,
    as it does for fault reports. The weight of the claims is not computed here
    (``claim_weighing``).
    """
    from src.utils import descriptor_claims

    if not any(c.type_name == SYNONYM_TYPE and c.positive and c.content for c in claims):
        return
    derived = [o for o in kept.opinions
               if o.positive and o.amount and o.content and kept.type_name(o) == SYNONYM_TYPE]
    local = local_formal_ids()
    # One check of the bibliography for all the derivations of the proof.
    bibliography = descriptor_claims.CheckedBibliography(kept.bibliography)
    for opinion in derived[:MAX_EVIDENCES_CHECKED]:
        try:
            pair = celaut_pb2.DescriptorPair.FromString(bytes(opinion.object))
        except DecodeError:
            continue
        descriptor_claims.verify_derivation(pair, opinion.content, bibliography, local)


def opinions_about(node_id: str) -> list:
    """The scores about ``node_id`` in the kept proofs of other nodes, as ``Opinion``s
    for ``nodo reputation`` (ledger ``offchain``). The share is the amount over the sum
    of the amounts of the proof, as on a ledger. Nothing is burned behind them."""
    from src.database.sql_connection import SQLConnection
    from src.reputation_system.opinions import Opinion

    node_id = (node_id or "").lower()
    out = []
    for row in SQLConnection().get_offchain_proofs():
        kept = read(row["proof"], verify=False)
        if kept is None:
            continue
        found = scores(kept)
        if node_id not in found:
            continue
        amount, positive = found[node_id]
        assigned = sum(total for total, _ in found.values())
        out.append(Opinion(
            ledger=OFFCHAIN_LEDGER, proof_id=kept.publisher, owner=kept.publisher,
            amount=int(amount), assigned_amount=int(assigned), positive=positive,
            published_at=int(kept.ts), box_id="", burned_nanoerg=0))
    return out
