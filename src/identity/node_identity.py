"""
Node identity keypair (issue #236): a node's own Ed25519 keypair, derived from a BIP-39
mnemonic of its own. Used as the ``peer_id`` a node presents to others and to sign its
``GetPeerInfo`` response (``Peer.public_key`` / ``Peer.signature``).

The identity is deliberately not a wallet on any ledger, tempting though it is to make
a reputation proof's R7 owner *be* the ``peer_id``: the comparison would be free, and
the price is permanent. R7 is the reputation contract's spending clause
(``INPUTS.exists { b.propositionBytes == SELF.R7[Coll[Byte]].get }``), so it can hold
nothing but an Ergo proposition -- an identity read out of it is an identity that must
stay spendable on Ergo forever, which makes Ergo a dependency of the peer-to-peer
layer, down to a node with no wallet being unable to serve or dial at all.

Nothing ties an identity to a ledger (REASON 6.8). On a ledger, the owner of a
reputation proof is a key of that ledger, and a reader weighs each proof by what the
ledger shows. The off-chain proof of a node is signed with its identity key.

There is exactly ONE identity mnemonic per node, ``identity.MNEMONIC``, generated on
first config load when unset. It never changes underneath the peers that recorded it,
and it is independent of every ``ledgers.*.WALLET_MNEMONIC``: adding, removing or
rotating a wallet leaves the node's name alone.
"""
import itertools
import string
from functools import lru_cache
from typing import Dict, Final, NamedTuple, Optional, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from mnemonic import Mnemonic

from src.utils import uri_facts
from protos import celaut_pb2
from src.utils.config import ConfigManager
from src.utils import keyvalue

# A raw Ed25519 public key is 32 bytes -> 64 hex characters.
_PUBLIC_KEY_HEX_LENGTH = 64
_HEX_DIGITS = frozenset(string.hexdigits.lower())

# Where the identity mnemonic lives. Deliberately not under `ledgers`: an identity that
# reads its key out of one ledger's section is an identity that ledger owns.
IDENTITY_MNEMONIC_KEY: Final[str] = "identity.MNEMONIC"

# Ed25519 takes a 32-byte seed, and BIP-39 yields 64. Rather than truncate -- which
# would make the identity key a prefix of anything else derived from that seed -- the
# seed is hashed with a personalisation string, so the same mnemonic could back another
# key for another purpose without either being derivable from the other. Blake2b for
# the same reason the peer digest uses it: one hash family across the identity path.
_SEED_PERSONALISATION: Final[bytes] = b"celaut-id"

# Domain separation for binding a client_id to the peer requesting it
# (GenerateClient, see gateway.GenerateClient / manager.generate_client_or_pow_required),
# for the same reason: this node's identity key also signs a Peer announcement
# and other payloads -- without a distinct prefix a signature made for one could be
# replayed as another.
# Domain separation for a balance statement (#570): the movements of an account that
# this node signs for its owner, who can hold it up as evidence of a charge.
_STATEMENT_PREFIX: Final[str] = "celaut-balance-statement:"

# Domain separation for a chat entry: a message of a conversation that this node keeps,
# signed as a receipt of the message of a client or as an answer of the operator. The
# conversation can be shown to others as evidence.
_CHAT_ENTRY_PREFIX: Final[str] = "celaut-chat-signature:"

# Domain separation for a price offer (#657): the maintenance terms that this node keeps
# for a start until ``valid_until``, which a caller can hold up against it.
_OFFER_PREFIX: Final[str] = "celaut-price-offer:"

# Domain separation for an execution receipt (#419, docs/EXECUTION_RECEIPTS.md): what
# this node signs about one execution it runs, which a client can hold up against it.
# Domain separation for an off-chain reputation proof (#652): the opinions of this node
# about other nodes, which any node can relay and check.
_REPUTATION_PROOF_PREFIX: Final[str] = "celaut-reputation-proof:"


def component_formal(pairs: Dict[str, str]) -> bytes:
    """``key=value`` lines, sorted by key, UTF-8: the canonical body of a ``formal``.

    Sorted so two nodes that declare the same parameters produce identical bytes
    whatever order they built them in -- this value is compared byte for byte, and it is
    covered by the announcement's signature, so it must not depend on iteration order.

    Lives beside the comparison rather than beside either of its callers: a signature
    scheme and an address's protocol stack are compared by the same function, so what
    they put in the field it reads has to be built the same way.
    """
    return "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs)).encode("utf-8")


class ComponentFormalError(ValueError):
    """A ``formal`` field could not be read as :func:`component_formal` bytes.

    Raised rather than returning what could be salvaged: a declaration this node
    cannot read whole is not a declaration that asked for less.
    """


def parse_component_formal(formal: bytes) -> Dict[str, str]:
    """The inverse of :func:`component_formal`: ``key=value`` lines back into pairs.

    Written beside it because the two have to agree, and because the field is
    authored by hand as often as it is built here -- a service spec carries its
    ``formal`` as literal bytes, and whoever typed them gets an error naming the line
    rather than a requirement silently missing a key.

    ``=`` splits on its **first** occurrence, so a value may contain one; a key may
    not, which costs nothing (keys here are identifiers) and is what keeps the
    encoding unambiguous in the direction that matters. A newline cannot appear in
    either, since it is the separator -- a component needing one is a component whose
    ``formal`` should point at a document instead of carrying it.

    Leading and trailing whitespace around the *document* is ignored, because a
    hand-written field arrives with a trailing newline more often than not. Nothing
    inside it is: a blank line, a line without ``=``, an empty key or a repeated key
    are each refused, the last one because two values for one key is a question this
    cannot answer by picking one.
    """
    try:
        text = bytes(formal).decode("utf-8")
    except UnicodeDecodeError as e:
        raise ComponentFormalError(f"formal is not UTF-8: {e}") from None

    text = text.strip()
    if not text:
        return {}

    pairs: Dict[str, str] = {}
    for number, line in enumerate(text.split("\n"), start=1):
        if "=" not in line:
            raise ComponentFormalError(
                f"formal line {number} is not a 'key=value' pair: {line!r}."
            )
        key, value = line.split("=", 1)
        if not key:
            raise ComponentFormalError(f"formal line {number} has an empty key: {line!r}.")
        if key in pairs:
            raise ComponentFormalError(
                f"formal declares {key!r} twice (line {number}). Which value was meant "
                "is not something this can decide, so neither is taken."
            )
        pairs[key] = value
    return pairs


def same_component(a, b) -> bool:
    """Whether two tags/prose/formal descriptors name the same thing.

    Public because it is not only a step inside :func:`same_component_stack`: a
    ``Service.Network`` is one such descriptor rather than a stack of them, so
    ``networks.match_networks`` compares a single pair directly. Anything carrying
    ``tags`` and ``formal`` can be passed -- a ``SignatureScheme.Protocol``, a
    ``Uri.Protocol``, a ``Contract.Ledger``, a ``Service.Network`` -- which is what
    declaring every replaceable component in the same shape is for.

    ``formal`` decides whenever **both** sides declare one, as the strictest and most
    machine-readable identity: two components pointing at different specifications name
    different things however their tags read, which is what makes the field worth
    declaring at all.

    Otherwise the tags decide, and there **one shared tag is enough**. The tags of a
    component are alternative names for the single thing it names, so two components
    that agree on any one of them have named the same thing twice: ``["tls", "tls1.3"]``
    and ``["tls1.3", "tls-1.3"]`` are one protocol under two vocabularies, and demanding
    the whole set match would refuse a peer for spelling it differently or for listing
    one synonym more. The looseness is deliberate -- these descriptors are loose by
    design (see ``Peer.SignatureScheme`` in celaut.proto), and where a shared generic
    tag would be too weak to conclude from, ``formal`` is how a component says so
    precisely.

    Being an intersection, the relation is reflexive and symmetric but **not
    transitive**: ``[a,b]`` matches ``[b,c]`` matches ``[c,d]``, and the ends do not
    match. Nothing here treats "the same component" as an equivalence class, and a
    caller that wants to group by it cannot rely on this to partition anything.

    A component declaring only ``formal`` against one declaring only tags shares
    nothing to compare and does not match: what each states is a thing the other never
    mentions.

    ``prose`` is not compared at all: it is human text this node has no way to judge,
    and making it decisive would refuse a peer for rewording a sentence.
    """
    formal_a, formal_b = bytes(a.formal), bytes(b.formal)
    if formal_a and formal_b:
        return formal_a == formal_b
    return bool(set(a.tags) & set(b.tags))


def same_declaration(a, b) -> bool:
    """Whether two components declare the very same thing, in full.

    The strict form of :func:`same_component`, for the places where the whole
    declaration is what has to agree -- a ledger a node pays into or reads proofs
    from. There a tag cannot stand in: a tag-only ``ergo`` ledger says nothing about
    the network, the units or how a deposit is bound, so a peer that declares only
    tags has not said what this node needs to check. Both sides must therefore carry
    a non-empty ``formal``, and those bytes must be equal. A layer of the transport
    stack also needs a non-empty ``formal``, but it is compared by protobuf's rules
    (``transport_stack.compatible_layers``), not byte for byte.

    ``same_component``'s tag fallback stays for descriptors that are loose by design
    (signature-scheme building blocks, a URI's transport, network slots).
    """
    formal_a, formal_b = bytes(a.formal), bytes(b.formal)
    return bool(formal_a) and bool(formal_b) and formal_a == formal_b


def normalize_public_key_hex(public_key_hex: str) -> Optional[str]:
    """Canonical form of an announced public key, or None if it is not one.

    The public key doubles as the ``peer_id``, so it must have exactly one spelling:
    ``bytes.fromhex`` accepts uppercase and skips ASCII whitespace, which would let
    ``"AB…"``, ``"ab…"`` and ``"a b…"`` all verify and each become a *separate* peer
    row for one node.
    """
    candidate = str(public_key_hex or "").strip().lower()
    if len(candidate) != _PUBLIC_KEY_HEX_LENGTH or not set(candidate) <= _HEX_DIGITS:
        return None
    return candidate


def get_identity_mnemonic() -> Optional[str]:
    """The mnemonic backing this node's identity keypair, or None if there is none.

    There is exactly ONE identity mnemonic in a node, ``identity.MNEMONIC``, and it is
    not any ledger's wallet. ConfigManager generates it on first load when unset, so
    this returns None only if the config was never loaded -- and it never changes
    underfoot, which matters because the derived public key IS this node's ``peer_id``:
    a second source would let the node's identity silently change (and orphan its
    deposits and reputation network-wide) the moment a wallet was added or removed.
    """
    mnemonic = str(ConfigManager().get(IDENTITY_MNEMONIC_KEY, "") or "").strip()
    return mnemonic if mnemonic and mnemonic != "auto" else None


@lru_cache(maxsize=4)
def _cached_keypair(mnemonic: str):
    """Memoized derivation for one mnemonic: ``(public key hex, Ed25519PrivateKey)``.

    Deriving costs a PBKDF2-HMAC-SHA512 (2048 rounds), and signing a ``Peer`` would pay
    it on every ``GetPeerInfo`` -- an unauthenticated RPC anyone can call. The identity
    key never changes for a given mnemonic, so cache it, keyed on the mnemonic itself
    rather than on nothing: a process only ever sees one, but a test (or the installer,
    minting the first one) may drive this with several.

    The BIP-39 seed is 64 bytes and Ed25519 wants 32, so it is hashed down rather than
    truncated: a truncation would make this key a prefix of whatever else that seed
    derives, while a personalised Blake2b leaves the two unrelated.
    """
    mnemo = Mnemonic("english")
    if not mnemo.check(mnemonic):
        raise ValueError("Invalid mnemonic phrase.")
    digest = hashes.Hash(hashes.BLAKE2b(64))
    digest.update(_SEED_PERSONALISATION + mnemo.to_seed(mnemonic, passphrase=""))
    private_key = ed25519.Ed25519PrivateKey.from_private_bytes(digest.finalize()[:32])
    public_key_hex = private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()
    return public_key_hex, private_key


def get_node_public_key_hex() -> Optional[str]:
    """This node's identity public key, as the 32-byte raw Ed25519 key in hex."""
    mnemonic = get_identity_mnemonic()
    if not mnemonic:
        return None
    return _cached_keypair(mnemonic)[0]


def canonical_contract_message(contract) -> str:
    """Deterministic encoding of one ``Contract`` (a ledger, a protocol and its xattrs)."""
    xattrs = ";".join(
        f"{key}={bytes(value).hex()}" for key, value in keyvalue.items(contract.xattrs)
    )
    return "~".join([
        contract.ledger.formal.hex(),
        ",".join(sorted(contract.ledger.tags)),
        contract.ledger.prose,
        contract.protocol.formal.hex(),
        ",".join(sorted(contract.protocol.tags)),
        contract.protocol.prose,
        xattrs,
    ])


def canonical_peer_payload(public_key_hex: str, ts: int, content_digest: str) -> str:
    """
    The exact string a ``Peer`` signature is computed over.

    ``content_digest`` is a digest of the content of the peer. The key and the time
    come before it.
    """
    return f"{public_key_hex}|{ts}|{content_digest}"


def sign_peer_payload(payload: str) -> Optional[str]:
    """Sign ``payload`` with this node's identity key, or None if none is configured."""
    mnemonic = get_identity_mnemonic()
    if not mnemonic:
        return None
    return _cached_keypair(mnemonic)[1].sign(payload.encode("utf-8")).hex()


def verify_peer_payload(public_key_hex: str, payload: str, signature_hex: str) -> bool:
    """Verify ``signature_hex`` over ``payload`` was produced by ``public_key_hex``.

    Rejects any public key that is not already in canonical form, so a caller cannot
    end up storing a non-canonical spelling as a ``peer_id``.
    """
    if normalize_public_key_hex(public_key_hex) != public_key_hex or not signature_hex:
        return False
    try:
        public_key = ed25519.Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(public_key_hex)
        )
        public_key.verify(bytes.fromhex(signature_hex), payload.encode("utf-8"))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def statement_payload(peer_id: str, statement_digest: str) -> str:
    """The exact string a node signs to vouch for a balance statement (#570).

    ``statement_digest`` is ``balance_statement.statement_digest``, which covers every
    field of the statement. Prefixed, as a receipt is (docs/EXECUTION_RECEIPTS.md), so
    that this signature cannot be read as any other thing that the key signs.
    """
    return f"{_STATEMENT_PREFIX}{peer_id}|{statement_digest}"


def chat_entry_payload(peer_id: str, entry_hash: str) -> str:
    """The exact string a node signs for a chat entry.

    ``entry_hash`` is ``chat_signature.entry_hash``, which covers every field of the
    entry but the signature, and the hash of the entry before it. The same shape as
    :func:`statement_payload`, with a prefix of its own.
    """
    return f"{_CHAT_ENTRY_PREFIX}{peer_id}|{entry_hash}"


def offer_payload(peer_id: str, offer_digest: str) -> str:
    """The exact string a node signs for its price offer (#657).

    ``offer_digest`` is ``signed_offer.offer_digest``, which covers every field of the
    offer but the signature. The same shape as :func:`statement_payload`, with a prefix
    of its own.
    """
    return f"{_OFFER_PREFIX}{peer_id}|{offer_digest}"


def reputation_proof_payload(peer_id: str, proof_digest: str) -> str:
    """The exact string a node signs for its off-chain reputation proof (#652).

    ``proof_digest`` is ``offchain_proof.proof_digest``, which covers every field of the
    proof but the signature. The same shape as :func:`statement_payload`, with a prefix
    of its own.
    """
    return f"{_REPUTATION_PROOF_PREFIX}{peer_id}|{proof_digest}"


