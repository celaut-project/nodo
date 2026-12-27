"""The signature schemes that this node knows (issue #729).

One table: scheme id, descriptor, key and signature sizes, derivation of a key from a
seed, and the sign and verify steps. No other module names an algorithm. A caller that
needs to sign or verify asks this table, by the id of the scheme, or by the size of a
public key (:func:`of_public_key`).

A node has one identity, in one scheme (REASON 6.8). The operator selects it with
``identity.SCHEME``, and the schemes that the node verifies with ``identity.ACCEPT_SCHEMES``.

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
from src.utils.formal_parts import parts_of

try:  # ML-DSA is in ``cryptography`` since 47. ``bash/requirements.txt`` pins a version that has it.
    from cryptography.hazmat.primitives.asymmetric import mldsa
except ImportError:  # an old library: the node still runs with Ed25519 only
    mldsa = None

ED25519: Final[str] = "ed25519"
ML_DSA_87: Final[str] = "ml-dsa-87"

# The names that this node knows. A name can be known and not runnable: ml-dsa-87 needs a
# ``cryptography`` that has ML-DSA. ``SCHEMES`` has only the schemes that run here.
KNOWN_NAMES: Final[Tuple[str, ...]] = (ED25519, ML_DSA_87)

SCHEME_KEY: Final[str] = "identity.SCHEME"
ACCEPT_KEY: Final[str] = "identity.ACCEPT_SCHEMES"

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
    personalisation: bytes         # for the key derivation: unlike for each scheme
    private_from_seed: Callable[[bytes], object]
    verify_raw: Callable[[bytes, bytes, bytes], bool]   # (public key, signature, message)

    def public_bytes(self, private_key) -> bytes:
        """The raw public key of ``private_key``."""
        return private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)

    def sign(self, private_key, message) -> bytes:
        """``message`` is a buffer: bytes, or a map of a file. It is not copied."""
        return private_key.sign(message)

    def verify(self, public_key: bytes, signature: bytes, message: bytes) -> bool:
        """True if ``signature`` is valid for ``public_key`` and ``message``. The sizes are checked.
        ``message`` is a buffer, as in :meth:`sign`. It is not copied."""
        if len(public_key) != self.public_key_bytes or len(signature) != self.signature_bytes:
            return False
        return self.verify_raw(bytes(public_key), bytes(signature), message)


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
        # One string for each scheme, so the keys of one mnemonic are not related.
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
    if not len(parts_of(descriptor)):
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


def names_of(value) -> List[str]:
    """The names in a value of ``identity.ACCEPT_SCHEMES``: a list, or a string that has
    names split by commas or spaces. Lowercase. Empty for no value."""
    return _names(value)


_WARNED: set = set()


def _warn_once(name: str, error: Exception) -> None:
    if name in _WARNED:
        return
    _WARNED.add(name)
    from src.utils.logger import LOGGER
    LOGGER(f"[identity] identity.ACCEPT_SCHEMES names {name!r}, and this node cannot run it "
           f"({error}). The node does not verify this scheme.")


def own() -> Scheme:
    """The scheme that this node signs with: ``identity.SCHEME``."""
    return get(_config(SCHEME_KEY, DEFAULT_SCHEME) or DEFAULT_SCHEME)


def accepted() -> List[Scheme]:
    """The schemes that this node verifies.

    ``identity.ACCEPT_SCHEMES`` (default: each scheme that the node knows). The scheme of
    the node itself is always in the list: a node must verify what it signed.

    A name that this node cannot run (for example ``ml-dsa-87`` with a ``cryptography``
    that has no ML-DSA) is left out, and the node writes a warning one time. The load of
    the configuration refuses a name that the node does not know (see
    ``config_validation.validate_identity_config``).
    """
    names = _names(_config(ACCEPT_KEY, None))
    chosen: List[Scheme] = []
    if names:
        for name in names:
            try:
                scheme = get(name)
            except UnknownScheme as error:
                _warn_once(name, error)
                continue
            if scheme not in chosen:
                chosen.append(scheme)
    else:
        chosen = list(SCHEMES.values())
    mine = own()
    if mine not in chosen:
        chosen.append(mine)
    return chosen


def is_accepted(scheme: Optional[Scheme]) -> bool:
    return scheme is not None and scheme in accepted()
