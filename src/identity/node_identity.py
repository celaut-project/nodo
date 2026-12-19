"""
Node identity keypair (issue #236): a node's own keypair, in one signature scheme
(``ed25519`` or ``ml-dsa-87``, ``identity.SCHEME``, issue #729), derived from a BIP-39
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

from cryptography.hazmat.primitives import hashes
from mnemonic import Mnemonic

from src.identity import schemes
from src.utils import uri_facts
from protos import celaut_pb2
from src.utils.config import ConfigManager

# A public key is the ``peer_id``, in the form of hexadecimal characters. Its size says its
# scheme (``schemes.PUBLIC_KEY_HEX_LENGTHS``): 64 characters for ed25519, 5184 for ml-dsa-87.
_HEX_DIGITS = frozenset(string.hexdigits.lower())

# Where the identity mnemonic lives. Deliberately not under `ledgers`: an identity that
# reads its key out of one ledger's section is an identity that ledger owns.
IDENTITY_MNEMONIC_KEY: Final[str] = "identity.MNEMONIC"

# Each scheme takes a 32-byte seed, and BIP-39 yields 64. Rather than truncate -- which
# would make the identity key a prefix of anything else derived from that seed -- the
# seed is hashed with a personalisation string, so the same mnemonic could back another
# key for another purpose without either being derivable from the other. Blake2b for
# the same reason the peer digest uses it: one hash family across the identity path.
# The string is of each scheme (``schemes.Scheme.personalisation``), so the keys of two
# schemes from one mnemonic are not related. For ed25519 it is ``celaut-id``, as always.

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


def _equal_formals(a, a_bibliography, b, b_bibliography) -> bool:
    """Whether the formals of ``a`` and ``b`` are equal by structure (``descriptor_file.equal``).
    A formal that breaks a rule of the contract is not equal to any."""
    from src.utils import descriptor_file
    try:
        return descriptor_file.equal(a, a_bibliography, b, b_bibliography)
    except ValueError:
        return False


def same_component(a, b, a_bibliography=None, b_bibliography=None) -> bool:
    """Whether two tags/prose/formal descriptors name the same thing.

    Public because it is not only a step inside :func:`same_component_stack`: a
    ``Service.Network`` is one such descriptor rather than a stack of them, so
    ``networks.match_networks`` compares a single pair directly. Anything carrying
    ``tags`` and ``formal`` can be passed -- a ``SignatureScheme.Protocol``, a
    ``Uri.Protocol``, a ``Contract.Ledger``, a ``Service.Network`` -- which is what
    declaring every replaceable component in the same shape is for.

    ``formal`` (equal by structure; ``a_bibliography`` and ``b_bibliography`` are the ones of
    the artifacts that hold the two sides) decides whenever **both** sides declare one, as the strictest and most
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
    if len(a.formal) and len(b.formal):
        return _equal_formals(a, a_bibliography, b, b_bibliography)
    return bool(set(a.tags) & set(b.tags))


def same_declaration(a, b, a_bibliography=None, b_bibliography=None) -> bool:
    """Whether two components declare the very same thing, in full.

    The strict form of :func:`same_component`, for the places where the whole
    declaration is what has to agree -- a ledger a node pays into or reads proofs
    from. There a tag cannot stand in: a tag-only ``ergo`` ledger says nothing about
    the network, the units or how a deposit is bound, so a peer that declares only
    tags has not said what this node needs to check. Both sides must therefore carry
    a non-empty ``formal``, and the two formals must be equal by structure. Each
    bibliography is the one of the artifact that holds its component (None: catalog form).

    ``same_component``'s tag fallback stays for descriptors that are loose by design
    (signature-scheme building blocks, a URI's transport, network slots).
    """
    return (bool(len(a.formal)) and bool(len(b.formal))
            and _equal_formals(a, a_bibliography, b, b_bibliography))


def normalize_public_key_hex(public_key_hex: str) -> Optional[str]:
    """Canonical form of an announced public key, or None if it is not one.

    The public key doubles as the ``peer_id``, so it must have exactly one spelling:
    ``bytes.fromhex`` accepts uppercase and skips ASCII whitespace, which would let
    ``"AB…"``, ``"ab…"`` and ``"a b…"`` all verify and each become a *separate* peer
    row for one node.
    """
    candidate = str(public_key_hex or "").strip().lower()
    if len(candidate) not in schemes.PUBLIC_KEY_HEX_LENGTHS or not set(candidate) <= _HEX_DIGITS:
        return None
    return candidate


# How many hexadecimal characters of a key a person sees (logs, TUI, CLI). The keys of every
# scheme start with uniform bytes (the first 32 bytes of an ML-DSA-87 public key are the
# seed ``rho`` of FIPS 204), so a short key of one scheme looks like one of another.
SHORT_KEY_LENGTH: Final[int] = 12


def short_key(peer_id: str, length: int = SHORT_KEY_LENGTH) -> str:
    """The first ``length`` hexadecimal characters of a public key, to show a peer.

    It is not an identifier: two keys can share it. Use the full key to name a peer.
    """
    return str(peer_id or "")[:length]


def scheme_of_public_key_hex(public_key_hex: str) -> Optional["schemes.Scheme"]:
    """The scheme of a public key in the canonical form, by its size. None if it is not a key."""
    normalized = normalize_public_key_hex(public_key_hex)
    if normalized is None or normalized != public_key_hex:
        return None
    return schemes.of_public_key(bytes.fromhex(normalized))


def get_node_scheme() -> "schemes.Scheme":
    """The scheme that this node signs with (``identity.SCHEME``)."""
    return schemes.own()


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


@lru_cache(maxsize=8)
def _keypair(mnemonic: str, scheme_id: str):
    """Memoized derivation for one mnemonic and one scheme:
    ``(public key hex, private key of the library)``.

    Deriving costs a PBKDF2-HMAC-SHA512 (2048 rounds), and signing a ``Peer`` would pay
    it on every ``GetPeerInfo`` -- an unauthenticated RPC anyone can call. The identity
    key never changes for a given mnemonic, so cache it, keyed on the mnemonic itself
    rather than on nothing: a process only ever sees one, but a test (or the installer,
    minting the first one) may drive this with several.

    The BIP-39 seed is 64 bytes and a scheme wants 32, so it is hashed down rather than
    truncated: a truncation would make this key a prefix of whatever else that seed
    derives, while a personalised Blake2b leaves the two unrelated. The personalisation is
    of the scheme, so the keys of two schemes from one mnemonic are unrelated too.
    """
    scheme = schemes.get(scheme_id)
    mnemo = Mnemonic("english")
    if not mnemo.check(mnemonic):
        raise ValueError("Invalid mnemonic phrase.")
    digest = hashes.Hash(hashes.BLAKE2b(64))
    digest.update(scheme.personalisation + mnemo.to_seed(mnemonic, passphrase=""))
    private_key = scheme.private_from_seed(digest.finalize()[:32])
    return scheme.public_bytes(private_key).hex(), private_key


def _cached_keypair(mnemonic: str):
    """``(public key hex, private key)`` of ``mnemonic`` in the scheme of this node."""
    return _keypair(mnemonic, schemes.own().id)


def get_node_public_key_hex() -> Optional[str]:
    """This node's identity public key, as the raw key of its scheme in hex."""
    mnemonic = get_identity_mnemonic()
    if not mnemonic:
        return None
    return _cached_keypair(mnemonic)[0]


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
    return schemes.own().sign(_cached_keypair(mnemonic)[1], payload.encode("utf-8")).hex()


def verify_peer_payload(public_key_hex: str, payload: str, signature_hex: str) -> bool:
    """Verify ``signature_hex`` over ``payload`` was produced by ``public_key_hex``.

    Rejects any public key that is not already in canonical form, so a caller cannot
    end up storing a non-canonical spelling as a ``peer_id``. The scheme is the one that
    the size of the key says. A scheme that is not in ``identity.ACCEPT_SCHEMES`` does
    not verify.
    """
    if normalize_public_key_hex(public_key_hex) != public_key_hex or not signature_hex:
        return False
    scheme = schemes.of_public_key(bytes.fromhex(public_key_hex))
    if not schemes.is_accepted(scheme):
        return False
    try:
        signature = bytes.fromhex(signature_hex)
    except ValueError:
        return False
    return scheme.verify(bytes.fromhex(public_key_hex), signature, payload.encode("utf-8"))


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


