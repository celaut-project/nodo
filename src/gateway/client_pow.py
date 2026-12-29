"""The proof of work that stands between a stranger and a new client (issue #361).

``GenerateClient`` takes no authentication -- it cannot, since it is how a caller gets
its first identity on this node -- so anybody who can reach the gateway can ask for as
many clients as they like, and each one costs a row and a free-tier credit. This module
is the price attached to that, once the node has already given away more than it meant
to: the first ``free_tier.WORK_FREE_CLIENTS`` clients are free. After them the
difficulty is 1, and it rises by one for each ``free_tier.CLIENTS_PER_DIFFICULTY_STEP``
more clients.

Three properties shape everything here:

**Stateless.** The node stores nothing about a challenge it issued -- no pending nonce,
no reserved ``client_seed``, no expiry. Everything a validation needs travels in the
challenge, and an HMAC over it is what makes that safe: the caller holds the challenge
and cannot change a field of it. That matters precisely because this is the DoS defence:
a defence that allocated a row per unauthenticated request would be the attack.

**The ``client_seed`` comes from the caller**, as a UUID4, and is authenticated inside the
challenge. So the node can answer "you already have that one" from a single indexed
lookup *before* hashing anything, and a solved challenge cannot be replayed to create
the same client twice -- the second attempt is refused at that lookup.

**The difficulty is the one in the challenge**, never the current global one. Difficulty
rises as clients are created, so a caller that started work at 2 and finished after the
node moved to 3 did the work it was asked for; charging it the new price would make a
valid challenge expire by nothing but other people's traffic.

**A challenge expires, by time only.** It holds ``expires_at`` (unix seconds, under the
MAC), and the node refuses it after that. Without it a caller could ask for many
challenges while the difficulty is low, keep them, and solve them after the difficulty
rose. The time is in ``communication.POW_CHALLENGE_VALID_SECONDS``. The node judges the
challenge with its own clock. The ``PoWRequired`` also carries ``expires_at`` and
``issued_at``, so a node that acts as a client can stop work on a challenge that is too
late, and ask for a new one. It counts ``expires_at - issued_at`` (both from the clock of
the peer) from the moment that it gets the message, so it does not need the two clocks to
agree (``local_deadline``).

**The id the node returns is not the seed the caller sent** (issue #727). The caller
sends a UUID4 as ``client_seed`` (required) and the challenge binds to it. The node creates the client under
``make_client_id(uuid4)``: the UUID4 plus a tag that only this node can compute. A random
``client_id`` fails ``verify_client_id`` with CPU only, before any rate limiter or DB read.
The caller must use the returned id from then on.

The secret backing the HMAC is derived from ``identity.MNEMONIC``, the node's own
identity seed, through a keyed Blake2b -- so it survives a restart (in-flight
challenges stay valid across one) and is unrelated to the Ed25519 key derived from the
same mnemonic, which is what the key of the Blake2b buys. A node with no identity yet
(config never loaded) falls back to 32 random bytes held in memory for the life of the
process: still sound, only forgetful, and the case does not arise on a running node.
"""
import hashlib
import hmac
import os
import secrets
import string
import time
from functools import lru_cache
from typing import Final, Optional, Tuple

from src.identity.node_identity import get_identity_mnemonic

# The one proof of work this node offers. Static, identical for every challenge: they
# describe the rule, and only `challenge` and `difficulty` in a `PoWRequired` vary.
from src.utils import descriptor_file

_POW = descriptor_file.read(
    __import__("os").path.join(
        descriptor_file.ROOT, "proof_of_work/blake2b-trailing-zeros.descriptor"
    )
)
POW_FORMAL: Final[bytes] = _POW.formal  # The authoring text of the formal (a file).


@lru_cache(maxsize=1)
def _required_prototype() -> bytes:
    from protos import celaut_pb2
    required = celaut_pb2.PoWRequired(descriptor=descriptor_file.as_message(_POW))
    required.bibliography.extend(descriptor_file.message_bibliography([required]))
    return required.SerializeToString()


# How long a challenge is valid, when nothing is configured.
DEFAULT_POW_CHALLENGE_VALID_SECONDS: Final[int] = 600


def local_deadline(expires_at: int, issued_at: int, received_at: float) -> Optional[float]:
    """The time, by the local clock, when a challenge stops being valid. None if unknown.

    ``expires_at`` and ``issued_at`` are the fields of the ``PoWRequired``, both by the
    clock of the peer. Their difference is how long the challenge lives, and it does not
    depend on the two clocks. It is counted from ``received_at``, the local time when the
    message came. A peer that sends no ``issued_at`` (zero) leaves only ``expires_at``,
    which is then compared with the local clock as it is. Zero ``expires_at`` is a peer
    that sends no time.
    """
    if not expires_at:
        return None
    if not issued_at:
        return float(expires_at)
    return received_at + max(0, expires_at - issued_at)


def required_message(challenge: str, difficulty: int, expires_at: int = 0,
                     issued_at: int = 0):
    """The ``PoWRequired`` for ``challenge``: the descriptor of the rule, with the bibliography
    that its references point to (REASON 3.16)."""
    from protos import celaut_pb2
    required = celaut_pb2.PoWRequired.FromString(_required_prototype())
    required.challenge = challenge
    required.difficulty = difficulty
    required.expires_at = expires_at
    required.issued_at = issued_at
    return required

# The defaults of ``free_tier.WORK_FREE_CLIENTS`` and ``free_tier.CLIENTS_PER_DIFFICULTY_STEP``.
DEFAULT_WORK_FREE_CLIENTS: Final[int] = 500
DEFAULT_CLIENTS_PER_DIFFICULTY_STEP: Final[int] = 500

# Separates the five fields of a challenge. None of them can contain it: the seed and the
# nonce are hex, the difficulty and the expiry are decimal, the mac is hex.
_FIELD_SEPARATOR: Final[str] = ":"

# 16 bytes, the size used for a salt that only has to be unique.
_NONCE_BYTES: Final[int] = 16

# Keeps this key unrelated to the Ed25519 identity key derived from the same mnemonic.
_SECRET_PERSONALISATION: Final[bytes] = b"celaut-gc-pow"

# Keeps the key of the client_id tag unrelated to the PoW key and to the identity key
# (issue #727).
_CLIENT_ID_PERSONALISATION: Final[bytes] = b"celaut-client-id"
_CLIENT_ID_CONTEXT: Final[bytes] = b"client-id"
_TAG_HEX_LENGTH: Final[int] = 32  # 16 bytes of the HMAC.

_HEX_DIGITS: Final = frozenset(string.hexdigits.lower())
_UUID4_HEX_LENGTH: Final[int] = 32

# Bounds a difficulty read off the wire. A challenge is authenticated, so this cannot be
# reached by a caller inventing one; it stops a corrupted or absurd value turning a
# validation into an endless string comparison, and caps what `solve_pow` will attempt.
MAX_DIFFICULTY: Final[int] = 64

# The longest challenge that `solve_pow` hashes. Each hash reads all of the challenge, and
# the clock is read between hashes, so a very long one overruns the deadline. The
# challenges of this node are less than 200 characters.
MAX_CHALLENGE_LENGTH: Final[int] = 4096

# The longest prefix that a client_id may carry (``dev-``, ``dev-external-``).
MAX_CLIENT_ID_PREFIX_LENGTH: Final[int] = 32


class PoWError(Exception):
    """A challenge or a solution this node will not accept."""


def is_uuid4_hex(client_id: str) -> bool:
    """True for the 32 lowercase hex characters of a ``uuid4().hex``.

    The id is chosen by the caller and then used as a primary key, so it is checked
    before it reaches the database rather than after.
    """
    candidate = str(client_id or "")
    return len(candidate) == _UUID4_HEX_LENGTH and set(candidate) <= _HEX_DIGITS


@lru_cache(maxsize=4)
def _client_id_key_for(mnemonic: str) -> bytes:
    return hashlib.blake2b(
        mnemonic.encode("utf-8"), key=_CLIENT_ID_PERSONALISATION, digest_size=32
    ).digest()


def client_id_key() -> bytes:
    """The key of the ``client_id`` tag. Never leaves this node.

    Derived from ``identity.MNEMONIC`` like ``server_secret``, with another
    Blake2b key, so the two keys are independent. A change of the mnemonic changes
    the key, and every id issued before stops verifying. A node with no mnemonic uses
    the random key of the process.
    """
    mnemonic = get_identity_mnemonic()
    if not mnemonic:
        return _process_secret()
    return _client_id_key_for(mnemonic)


def _client_id_tag(prefix: str, uuid4_hex: str) -> str:
    material = _CLIENT_ID_CONTEXT + prefix.encode("utf-8") + uuid4_hex.encode("utf-8")
    return hmac.new(client_id_key(), material, hashlib.sha256).hexdigest()[:_TAG_HEX_LENGTH]


def make_client_id(uuid4_hex: str, prefix: str = "") -> str:
    """``prefix + uuid4_hex + tag``: a ``client_id`` that this node can verify with CPU only.

    ``tag = HMAC-SHA256(key, "client-id" || prefix || uuid4_hex)[:16]``, in hex. The
    ``prefix`` (``dev-`` for the dev clients of the node) is under the tag, so nobody can
    make a second valid id out of one by changing it.
    """
    if not is_uuid4_hex(uuid4_hex):
        raise PoWError("The seed must be the 32 hex characters of a UUID4.")
    return f"{prefix}{uuid4_hex}{_client_id_tag(prefix, uuid4_hex)}"


def verify_client_id(client_id: str) -> bool:
    """Whether this node issued ``client_id``. CPU only: no database, no I/O.

    It does not say that the client still exists: a deleted client keeps a valid tag.
    """
    candidate = str(client_id or "")
    body_length = _UUID4_HEX_LENGTH + _TAG_HEX_LENGTH
    if len(candidate) < body_length or len(candidate) > MAX_CLIENT_ID_PREFIX_LENGTH + body_length:
        return False
    prefix = candidate[:-body_length]
    uuid4_hex = candidate[-body_length:-_TAG_HEX_LENGTH]
    tag = candidate[-_TAG_HEX_LENGTH:]
    if not is_uuid4_hex(uuid4_hex) or not set(tag) <= _HEX_DIGITS:
        return False
    try:
        return hmac.compare_digest(_client_id_tag(prefix, uuid4_hex), tag)
    except UnicodeEncodeError:
        return False


def current_difficulty(existing_clients: int, free_clients: int, per_step: int) -> int:
    """How much work the next client costs, given how many this node already has.

    0 while the node has fewer than ``free_clients`` clients. After that it is 1, plus
    one for each ``per_step`` more clients. This function has no ceiling; a challenge
    above ``MAX_DIFFICULTY`` is refused, so the node then gives no new client. A negative ``free_clients`` or a
    ``per_step`` below 1 has no meaning and is refused.
    """
    if free_clients < 0:
        raise ValueError(f"WORK_FREE_CLIENTS must be 0 or more, got {free_clients}.")
    if per_step <= 0:
        raise ValueError(f"CLIENTS_PER_DIFFICULTY_STEP must be positive, got {per_step}.")
    existing = max(0, int(existing_clients))
    if existing < free_clients:
        return 0
    return 1 + (existing - free_clients) // per_step


@lru_cache(maxsize=1)
def _process_secret() -> bytes:
    """The fallback secret, for a node that has no identity mnemonic to derive from."""
    return secrets.token_bytes(32)


def server_secret() -> bytes:
    """The key the challenge MAC is computed under. Never leaves this node.

    Derived from the node's identity mnemonic so that a restart does not invalidate
    every challenge a caller is currently solving. It is not a per-client secret and it
    is not stored beside a client: the same key authenticates every challenge, which is
    all an integrity tag needs.
    """
    mnemonic = get_identity_mnemonic()
    if not mnemonic:
        return _process_secret()
    return hashlib.blake2b(
        mnemonic.encode("utf-8"), key=_SECRET_PERSONALISATION, digest_size=32
    ).digest()


def _mac(client_seed: str, nonce: str, difficulty: int, expires_at: int, secret: bytes) -> str:
    """HMAC-SHA256 over the four authenticated fields, in a fixed order."""
    material = _FIELD_SEPARATOR.join((client_seed, nonce, str(difficulty), str(expires_at)))
    return hmac.new(secret, material.encode("utf-8"), hashlib.sha256).hexdigest()


def make_challenge(client_seed: str, difficulty: int, secret: bytes, expires_at: int,
                   nonce: Optional[str] = None) -> str:
    """``client_seed:nonce:difficulty:expires_at:mac``. ``expires_at`` is unix seconds.

    Deterministic given the nonce, so the node re-derives the MAC on the retry instead
    of remembering it. ``nonce`` is only ever passed in by a test; a caller of this on
    the serving path gets a fresh random one, which is what keeps two challenges for the
    same id and difficulty from being the same string.
    """
    if not is_uuid4_hex(client_seed):
        raise PoWError("client_seed must be the 32 hex characters of a UUID4.")
    if difficulty < 0 or difficulty > MAX_DIFFICULTY:
        raise PoWError(f"difficulty out of range: {difficulty}")
    nonce = nonce if nonce is not None else os.urandom(_NONCE_BYTES).hex()
    return _FIELD_SEPARATOR.join(
        (client_seed, nonce, str(difficulty), str(int(expires_at)),
         _mac(client_seed, nonce, difficulty, int(expires_at), secret))
    )


def parse_and_verify_challenge(challenge: str, secret: bytes,
                               now: Optional[float] = None) -> Tuple[str, str, int]:
    """Unpack a challenge this node issued, or raise.

    Returns ``(client_seed, nonce, difficulty)``, and nothing in the challenge may be
    trusted until it has come back through here: the MAC is what says the node itself
    wrote those three values. Raises `PoWError` on anything else -- a wrong shape, a
    difficulty that is not a number, a MAC that does not match, a challenge that expired
    (``now`` defaults to the clock of this node).
    """
    parts = str(challenge or "").split(_FIELD_SEPARATOR)
    if len(parts) != 5:
        raise PoWError("Malformed challenge.")
    client_seed, nonce, raw_difficulty, raw_expires_at, mac = parts

    try:
        difficulty = int(raw_difficulty)
        expires_at = int(raw_expires_at)
    except ValueError:
        raise PoWError("Malformed challenge: difficulty and expiry are integers.")

    # Recomputing the MAC over the *received* fields is the whole check: it fails for a
    # changed id, a changed nonce and a changed difficulty alike, because all three are
    # in the material. compare_digest because this runs for anonymous callers.
    expected = _mac(client_seed, nonce, difficulty, expires_at, secret)
    if not hmac.compare_digest(expected, mac):
        raise PoWError("Invalid challenge MAC.")

    if (time.time() if now is None else now) > expires_at:
        raise PoWError("The challenge expired. Ask for a new one.")

    # After the MAC, so a caller cannot tell a rejected-for-shape challenge from a
    # forged one by which complaint it gets. These hold for anything this node issued.
    if not is_uuid4_hex(client_seed) or difficulty < 0 or difficulty > MAX_DIFFICULTY:
        raise PoWError("Invalid challenge contents.")

    return client_seed, nonce, difficulty


def pow_digest(challenge: str, solution: str) -> str:
    """``Blake2b(challenge || solution).hexdigest()`` -- the rule `POW_FORMAL` states."""
    return hashlib.blake2b(
        challenge.encode("utf-8") + str(solution or "").encode("utf-8")
    ).hexdigest()


def verify_solution(challenge: str, solution: str, difficulty: int) -> bool:
    """Whether ``solution`` answers ``challenge`` at ``difficulty``.

    ``difficulty`` is the caller's job to take from the challenge, not from the node's
    current global one -- see this module's docstring. Difficulty 0 accepts anything,
    including no solution at all, which is the "no proof of work required" case falling
    out of the same rule rather than being a second path.
    """
    if difficulty <= 0:
        return True
    return pow_digest(challenge, solution).endswith("0" * difficulty)


def solve_pow(challenge: str, difficulty: int, deadline: Optional[float] = None) -> str:
    """Do the work: the smallest counter whose digest ends in ``difficulty`` zeros.

    Counting from 0 rather than searching randomly, so a solution is reproducible and a
    test is not at the mercy of chance. Expected cost is 16**difficulty hashes.

    ``deadline`` (unix seconds) is the ``expires_at`` of the challenge. The work stops
    with `PoWError` when the clock passes it: a solution that comes later is refused.
    A ``challenge`` longer than `MAX_CHALLENGE_LENGTH` is refused with `PoWError` too.
    """
    if len(challenge) > MAX_CHALLENGE_LENGTH:
        raise PoWError(f"Refusing a challenge of {len(challenge)} characters.")
    if difficulty <= 0:
        return ""
    if difficulty > MAX_DIFFICULTY:
        raise PoWError(f"Refusing to solve a difficulty of {difficulty}.")
    suffix = "0" * difficulty
    nonce = 0
    while True:
        solution = str(nonce)
        if pow_digest(challenge, solution).endswith(suffix):
            return solution
        nonce += 1
        if deadline is not None and nonce % 1024 == 0 and time.time() > deadline:
            raise PoWError("The challenge expired before the work ended.")
