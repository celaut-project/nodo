"""The opinion types that nodo uses on the Ergo reputation contract.

R4 of a proof box holds the 32 bytes of the blake2b-256 digest of the authoring formal of
the opinion type (the digest part of the id ``<type>:<digest>`` of its file). This digest
is a local handle of the Ergo box. It is not an id of the descriptor on the wire. The box
holds no hash type.
A reader maps R4 to a type only with the constants of this module. A box with another R4
is of an unknown type, and a reader skips it.

The digests are not copied into the code: this module reads the formal of each type from
``contract/descriptors/opinion_types/<name>.descriptor`` and calculates its digest when it
loads. The checkout of the node holds ``contract/``. If a file is missing or has a wrong
format, the import fails and the node does not start.

R5 holds the bytes of the object, as the type gives them. For the types of a node, they
are the bytes of its public key: the ``peer_id`` is their lowercase base 16 text. For
``plain-text``, they are the UTF-8 bytes of the text. For the types of a pair of
descriptors, the box holds in R5 the digest of the ``Signed`` that holds the opinion
(``claim_box``), and the reader takes the object from that ``Signed``.
"""
import hashlib
import os
from typing import Dict, Optional

from src.utils import descriptor_file
from src.utils.formal_parts import FormalPartsError
from src.utils.formal_parts import parts_of

CELAUT_NODE = "celaut-node"
CELAUT_NODE_FAULT = "celaut-node-fault"
CELAUT_NODE_LOCATOR = "celaut-node-locator"
PLAIN_TEXT = "plain-text"
DESCRIPTOR_SYNONYM = "descriptor-synonym"
DESCRIPTOR_SUBSET = "descriptor-subset"

TYPES_FOLDER = os.path.join(descriptor_file.ROOT, "opinion_types")


def _r4_of_descriptor(name: str) -> bytes:
    """The R4 of the type ``name``: the blake2b-256 digest of the formal of its descriptor."""
    path = os.path.join(TYPES_FOLDER, name + descriptor_file.SUFFIX)
    try:
        formal = descriptor_file.read(path).formal
    except (OSError, descriptor_file.DescriptorFileError) as e:
        raise RuntimeError(f"Cannot read the descriptor of the opinion type {name!r} ({path}): {e}") from e
    return hashlib.blake2b(formal, digest_size=32).digest()


CELAUT_NODE_R4 = _r4_of_descriptor(CELAUT_NODE)
CELAUT_NODE_FAULT_R4 = _r4_of_descriptor(CELAUT_NODE_FAULT)
CELAUT_NODE_LOCATOR_R4 = _r4_of_descriptor(CELAUT_NODE_LOCATOR)
PLAIN_TEXT_R4 = _r4_of_descriptor(PLAIN_TEXT)
DESCRIPTOR_SYNONYM_R4 = _r4_of_descriptor(DESCRIPTOR_SYNONYM)
DESCRIPTOR_SUBSET_R4 = _r4_of_descriptor(DESCRIPTOR_SUBSET)

R4_OF_TYPE: Dict[str, bytes] = {
    CELAUT_NODE: CELAUT_NODE_R4,
    CELAUT_NODE_FAULT: CELAUT_NODE_FAULT_R4,
    CELAUT_NODE_LOCATOR: CELAUT_NODE_LOCATOR_R4,
    PLAIN_TEXT: PLAIN_TEXT_R4,
    DESCRIPTOR_SYNONYM: DESCRIPTOR_SYNONYM_R4,
    DESCRIPTOR_SUBSET: DESCRIPTOR_SUBSET_R4,
}
TYPE_OF_R4: Dict[bytes, str] = {r4: name for name, r4 in R4_OF_TYPE.items()}

# The types whose object is the public key of a node.
NODE_OBJECT_TYPES = frozenset({CELAUT_NODE, CELAUT_NODE_FAULT, CELAUT_NODE_LOCATOR})

# The bytes of the digest of a ``Signed`` in R5.
SIGNED_DIGEST_BYTES = 32

# The types whose object is a serialized ``DescriptorPair``.
PAIR_OBJECT_TYPES = frozenset({DESCRIPTOR_SYNONYM, DESCRIPTOR_SUBSET})


def descriptor_of(type_name: str):
    """The descriptor of the type ``type_name``, read from its file, as a new message."""
    return descriptor_file.load_message(f"opinion_types/{type_name}{descriptor_file.SUFFIX}")


def type_of_descriptor(descriptor, bibliography=None) -> Optional[str]:
    """The name of the type that ``descriptor`` is equal to, or None if nodo does not use it.

    The comparison is by structure (``descriptor_file.equal``). ``bibliography`` is the
    bibliography of the artifact that holds ``descriptor``. ``None`` says that the
    descriptor is in catalog form. A descriptor with no formal, or with a bibliography
    that breaks a rule, is of no type.
    """
    if not len(parts_of(descriptor)):
        return None
    for name in R4_OF_TYPE:
        try:
            if descriptor_file.equal(descriptor_of(name), None, descriptor, bibliography):
                return name
        except FormalPartsError:
            return None
    return None


def r4_of(type_name: str) -> bytes:
    """The R4 of the type ``type_name``. Raises ValueError for a type that nodo does not use."""
    try:
        return R4_OF_TYPE[type_name]
    except KeyError:
        raise ValueError(f"Unknown opinion type: {type_name!r}") from None


def type_of(r4: bytes) -> Optional[str]:
    """The name of the type with the R4 ``r4``, or None if nodo does not know it."""
    return TYPE_OF_R4.get(bytes(r4))


def object_to_bytes(type_name: str, value: str) -> bytes:
    """The bytes of R5 for the object ``value`` of the type ``type_name``.

    ``value`` is the ``peer_id`` (base 16 text of a public key) for the types of a node,
    the text itself for ``plain-text``, and the base 16 text of the digest of the ``Signed``
    for the types of a pair of descriptors. Raises ValueError if the value does not fit
    the type.
    """
    if type_name in NODE_OBJECT_TYPES:
        return bytes.fromhex(value)
    if type_name == PLAIN_TEXT:
        return value.encode("utf-8")
    if type_name in PAIR_OBJECT_TYPES:
        digest = bytes.fromhex(value)
        if len(digest) != SIGNED_DIGEST_BYTES:
            raise ValueError(f"The digest of a Signed has {SIGNED_DIGEST_BYTES} bytes, "
                             f"not {len(digest)}")
        return digest
    raise ValueError(f"Unknown opinion type: {type_name!r}")


def object_of_bytes(type_name: str, data: bytes) -> Optional[str]:
    """R5 as text (the ``peer_id``, the text or the digest of the ``Signed``), or None if it
    does not fit."""
    if type_name in NODE_OBJECT_TYPES:
        return bytes(data).hex()
    if type_name == PLAIN_TEXT:
        try:
            return bytes(data).decode("utf-8")
        except UnicodeDecodeError:
            return None
    if type_name in PAIR_OBJECT_TYPES and len(data) == SIGNED_DIGEST_BYTES:
        return bytes(data).hex()
    return None
