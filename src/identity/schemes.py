"""The signature schemes that this node knows (issue #729).

One table: scheme id, descriptor, key and signature sizes, derivation of a key from a
seed, and the sign and verify steps. No other module names an algorithm. A caller that
needs to sign or verify asks this table, by the id of the scheme, or by the size of a
public key (:func:`of_public_key`).

A node has one identity, in one scheme (REASON 6.8). The operator selects it with
``identity.SCHEME``, and the schemes that the node verifies with ``identity.ACCEPT_SCHEMES``.
``identity.MIN_SCHEME`` is an optional floor: a scheme that is weaker is not accepted.

The public key is the ``peer_id`` in each scheme, and the sizes of the keys are different,
so a key names its scheme: 32 bytes is ``ed25519`` and 2592 bytes is ``ml-dsa-87``.
``Signed.Body.scheme`` says the same thing in the contract, and :func:`signed.verify`
checks that the two agree.
"""
from __future__ import annotations

from typing import Callable, Dict, Final, List, NamedTuple, Optional, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

try:  # ML-DSA is in ``cryptography`` since 47. ``bash/requirements.txt`` pins a version that has it.
    from cryptography.hazmat.primitives.asymmetric import mldsa
except ImportError:  # an old library: the node still runs with Ed25519 only
    mldsa = None

ED25519: Final[str] = "ed25519"
ML_DSA_87: Final[str] = "ml-dsa-87"

SCHEME_KEY: Final[str] = "identity.SCHEME"
ACCEPT_KEY: Final[str] = "identity.ACCEPT_SCHEMES"
MIN_KEY: Final[str] = "identity.MIN_SCHEME"

# The scheme that a node uses if the operator selects none, and the one a key of an
# unknown size is read as (it then does not verify).
DEFAULT_SCHEME: Final[str] = ED25519


class UnknownScheme(ValueError):
    """The name of a scheme that this node does not know, or cannot run."""


class Scheme(NamedTuple):
    id: str
    descriptor_rel: str            # path under ``contract/descriptors/``
    public_key_bytes: int
    signature_bytes: int
    strength: int                  # a higher number is a stronger scheme (``identity.MIN_SCHEME``)
    personalisation: bytes         # for the key derivation: unlike for each scheme
    private_from_seed: Callable[[bytes], object]
    verify_raw: Callable[[bytes, bytes, bytes], bool]   # (public key, signature, message)

    def public_bytes(self, private_key) -> bytes:
        """The raw public key of ``private_key``."""
        return private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)

    def sign(self, private_key, message: bytes) -> bytes:
        return private_key.sign(bytes(message))

    def verify(self, public_key: bytes, signature: bytes, message: bytes) -> bool:
        """True if ``signature`` is valid for ``public_key`` and ``message``. The sizes are checked."""
        if len(public_key) != self.public_key_bytes or len(signature) != self.signature_bytes:
            return False
        return self.verify_raw(bytes(public_key), bytes(signature), bytes(message))


def _checked(load_public: Callable[[bytes], object]):
    def verify(public_key: bytes, signature: bytes, message: bytes) -> bool:
        try:
            load_public(public_key).verify(signature, message)
        except (InvalidSignature, ValueError, TypeError):
            return False
        return True
    return verify


def _table() -> Dict[str, Scheme]:
    table = {ED25519: Scheme(
        id=ED25519,
        descriptor_rel="signatures/schemes/ed25519.descriptor",
        public_key_bytes=32,
        signature_bytes=64,
        strength=1,
        # The value that this derivation always used: the same mnemonic, the same key.
        personalisation=b"celaut-id-ed25519",
        private_from_seed=ed25519.Ed25519PrivateKey.from_private_bytes,
        verify_raw=_checked(ed25519.Ed25519PublicKey.from_public_bytes),
    )}
    if mldsa is not None:
        table[ML_DSA_87] = Scheme(
            id=ML_DSA_87,
            descriptor_rel="signatures/schemes/ml-dsa-87.descriptor",
            public_key_bytes=2592,
            signature_bytes=4627,
            strength=2,
            personalisation=b"celaut-id-ml-dsa-87",
            # The 32-byte seed of the key generation of FIPS 204.
            private_from_seed=mldsa.MLDSA87PrivateKey.from_seed_bytes,
            verify_raw=_checked(mldsa.MLDSA87PublicKey.from_public_bytes),
        )
    return table


SCHEMES: Final[Dict[str, Scheme]] = _table()

# The sizes, in hexadecimal characters, of the text form of a public key (the ``peer_id``).
PUBLIC_KEY_HEX_LENGTHS: Final[Tuple[int, ...]] = tuple(
    sorted({2 * s.public_key_bytes for s in SCHEMES.values()}))


def get(scheme_id: str) -> Scheme:
    """The scheme named ``scheme_id``. Raises :class:`UnknownScheme`."""
    try:
        return SCHEMES[str(scheme_id).strip().lower()]
    except KeyError:
        known = ", ".join(sorted(SCHEMES))
        if str(scheme_id).strip().lower() == ML_DSA_87:
            raise UnknownScheme(
                "ml-dsa-87 needs cryptography 47 or later (bash/requirements.txt pins one).")
        raise UnknownScheme(f"Unknown signature scheme {scheme_id!r}. This node knows: {known}.")


def of_public_key(public_key: bytes) -> Optional[Scheme]:
    """The scheme of a raw public key, by its size. None if no scheme has that size."""
    for scheme in SCHEMES.values():
        if len(public_key) == scheme.public_key_bytes:
            return scheme
    return None


def of_descriptor(descriptor, bibliography=()) -> Optional[Scheme]:
    """The scheme that ``descriptor`` is, by structure (:func:`descriptor_file.equal`), or
    None. It does not look at ``identity.ACCEPT_SCHEMES``: see :func:`accepted`."""
    from src.utils import descriptor_file
    if not len(descriptor.formal):
        return None
    for scheme in SCHEMES.values():
        try:
            if descriptor_file.equal(
                    descriptor, bibliography, descriptor_file.load_message(scheme.descriptor_rel), None):
                return scheme
        except descriptor_file.FormalPartsError:
            return None
    return None


def descriptor_of(scheme: Scheme):
    """The ``Descriptor`` of ``scheme``, in catalog form, read from ``contract/descriptors/``."""
    from src.utils import descriptor_file
    return descriptor_file.load_message(scheme.descriptor_rel)


# --- configuration ---------------------------------------------------------------------

def _config(key: str, default=None):
    from src.utils.config import ConfigManager
    return ConfigManager().get(key, default)


def _names(value) -> List[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        value = [part for part in value.replace(",", " ").split()]
    return [str(item).strip().lower() for item in value]


def own() -> Scheme:
    """The scheme that this node signs with: ``identity.SCHEME``."""
    return get(_config(SCHEME_KEY, DEFAULT_SCHEME) or DEFAULT_SCHEME)


def minimum() -> Optional[Scheme]:
    """The weakest scheme that this node accepts: ``identity.MIN_SCHEME``. None if no floor."""
    names = _names(_config(MIN_KEY, None))
    return get(names[0]) if names else None


def accepted() -> List[Scheme]:
    """The schemes that this node verifies.

    ``identity.ACCEPT_SCHEMES`` (default: each scheme that the node knows), without the
    schemes that are weaker than ``identity.MIN_SCHEME``. The scheme of the node itself is
    always in the list: a node must verify what it signed. A ``MIN_SCHEME`` that is
    stronger than the scheme of the node is a contradiction, and it raises.
    """
    names = _names(_config(ACCEPT_KEY, None))
    chosen = [get(name) for name in names] if names else list(SCHEMES.values())
    mine = own()
    floor = minimum()
    if floor is not None and mine.strength < floor.strength:
        raise UnknownScheme(
            f"{MIN_KEY} is {floor.id}, but {SCHEME_KEY} is {mine.id}, which is weaker.")
    if mine not in chosen:
        chosen.append(mine)
    if floor is not None:
        chosen = [s for s in chosen if s.strength >= floor.strength]
    return chosen


def is_accepted(scheme: Optional[Scheme]) -> bool:
    return scheme is not None and scheme in accepted()
