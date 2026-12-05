"""The Signed envelope: one form for every signed message of the contract (REASON 6.2).

A party signs the exact bytes of a serialized ``Signed.Body``. A reader verifies those
bytes as they came, and never serializes the body again.
"""
from __future__ import annotations

import functools

from typing import List, NamedTuple, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519
from google.protobuf.descriptor import FieldDescriptor

from protos import celaut_pb2 as celaut
from src.identity import node_identity
from src.identity.node_identity import normalize_public_key_hex
from src.utils import descriptor_file

ED25519_REL = "signatures/schemes/ed25519.descriptor"


def signature_scheme() -> celaut.Descriptor:
    """This node's signature scheme, read from ``contract/descriptors/``."""
    return descriptor_file.load_message(ED25519_REL)


def descriptors_in(msg) -> List[celaut.Descriptor]:
    """Every ``celaut.Descriptor`` in ``msg``, at any depth."""
    out: List[celaut.Descriptor] = []
    if msg is None:
        return out
    for field, value in msg.ListFields():
        if field.type != FieldDescriptor.TYPE_MESSAGE:
            continue
        repeated = field.label == FieldDescriptor.LABEL_REPEATED
        if field.message_type.full_name == "celaut.Descriptor":
            out.extend(value if repeated else [value])
            continue
        children = value if repeated else [value]
        for child in children:
            out.extend(descriptors_in(child))
    return out


def signed_bibliography(formals) -> List[celaut.Descriptor]:
    """The bibliography that this node writes in a ``Signed.Body``.

    Each descriptor of ``contract/descriptors/`` that ``formals`` name, at any depth,
    one time, in the order of the bytes of their formals. Documents are left out: they
    name files of many megabytes, and the message names them by their ids (the writer
    selects the entries, REASON 2.9). An id that is not a file of the contract (for
    example a ``.proto`` file of a schema) is left out too.
    """
    return [celaut.Descriptor.FromString(data)
            for data in _bibliography_bytes(tuple(bytes(f) for f in formals))]


@functools.lru_cache(maxsize=256)
def _bibliography_bytes(formals: tuple) -> tuple:
    # The files of the contract do not change while the node runs, and a tunnel signs a
    # checkpoint with the same formals each time: one walk of the descriptors for each
    # set of formals, not one for each signature.
    return tuple(d.SerializeToString() for d in descriptor_file.bibliography_messages(
        list(formals), documents=False, strict=False))


def body_for(content, signer: bytes,
             context: Optional[celaut.Descriptor] = None) -> celaut.Signed.Body:
    """The ``Signed.Body`` of ``content`` by the key ``signer`` (raw bytes), before it
    is signed.

    ``context`` is the schema of the content. Absent, it is the schema of the type of
    ``content`` (``src/identity/schemas.py``). The bibliography holds each descriptor
    that the formals of the context, of the scheme and of each ``Descriptor`` in the
    content name (:func:`signed_bibliography`).
    """
    if context is None:
        from src.identity import schemas
        context = schemas.of_message(content)
    scheme = signature_scheme()
    formals = [bytes(context.formal), bytes(scheme.formal)]
    formals.extend(bytes(d.formal) for d in descriptors_in(content) if d.formal)
    return celaut.Signed.Body(
        context=context,
        signer=bytes(signer),
        scheme=scheme,
        content=content.SerializeToString(),
        bibliography=signed_bibliography(formals),
    )


def body_of(content, context: Optional[celaut.Descriptor] = None) -> Optional[celaut.Signed.Body]:
    """The ``Signed.Body`` of ``content`` by this node (:func:`body_for`). None if this
    node has no identity key."""
    # Through the module: a test, or a reload of the configuration, changes the key there.
    hex_key = node_identity.get_node_public_key_hex()
    if not hex_key or not node_identity.get_identity_mnemonic():
        return None
    return body_for(content, bytes.fromhex(hex_key), context)


def public_bytes(private_key: ed25519.Ed25519PrivateKey) -> bytes:
    """The 32 raw bytes of the public key of ``private_key``: the signer of a body."""
    from cryptography.hazmat.primitives import serialization
    return private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def wrap_with(content, private_key: ed25519.Ed25519PrivateKey,
              context: Optional[celaut.Descriptor] = None) -> celaut.Signed:
    """Sign ``content`` with ``private_key`` as a ``Signed``: for a key that is not read
    from the configuration of the node (a test, or a cached key)."""
    body = body_for(content, public_bytes(private_key), context).SerializeToString()
    return celaut.Signed(body=body, signature=private_key.sign(body))


def sign_body(body_bytes: bytes) -> Optional[celaut.Signed]:
    """A ``Signed`` of the exact bytes ``body_bytes``. None if this node has no identity key."""
    mnemonic = node_identity.get_identity_mnemonic()
    if not mnemonic:
        return None
    signature = node_identity._cached_keypair(mnemonic)[1].sign(bytes(body_bytes))
    return celaut.Signed(body=bytes(body_bytes), signature=signature)


def wrap(content, context: Optional[celaut.Descriptor] = None) -> Optional[celaut.Signed]:
    """Sign ``content`` as a ``Signed`` (:func:`body_of`). None if this node has no identity key."""
    body = body_of(content, context)
    if body is None:
        return None
    return sign_body(body.SerializeToString())


def knows_scheme(scheme: celaut.Descriptor) -> bool:
    """True if this node can verify ``scheme``: its formal is the formal of ed25519."""
    formal = bytes(scheme.formal)
    return bool(formal) and formal == bytes(signature_scheme().formal)


def verify(signed: celaut.Signed) -> bool:
    """True if ``signed.signature`` verifies over ``signed.body`` with the body signer.

    A scheme that this node does not know, or an empty formal of the scheme, reads as
    not signed (``Signed.signature``).
    """
    if not signed.body or not signed.signature:
        return False
    try:
        body = celaut.Signed.Body.FromString(signed.body)
    except Exception:
        return False
    if not body.signer or not knows_scheme(body.scheme):
        return False
    public_key_hex = body.signer.hex()
    if normalize_public_key_hex(public_key_hex) != public_key_hex:
        return False
    try:
        public_key = ed25519.Ed25519PublicKey.from_public_bytes(body.signer)
        public_key.verify(bytes(signed.signature), signed.body)
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def content(signed: celaut.Signed, cls):
    """Parse ``cls`` from the body content. None if the body does not parse."""
    try:
        body = celaut.Signed.Body.FromString(signed.body)
        return cls.FromString(body.content)
    except Exception:
        return None


class Opened(NamedTuple):
    """A ``Signed`` that verifies, with its body and its parsed content."""
    signer_hex: str
    body: celaut.Signed.Body
    content: object


def open_signed(signed: celaut.Signed, cls) -> Optional[Opened]:
    """The content of ``signed`` as a ``cls``, or None.

    None if the signature does not verify, if the context is not the schema of ``cls``
    that this node knows (``Signed.Body.context``), or if the content does not parse.
    The bibliography never makes a reader refuse a message (REASON 2.9), so it is not
    read here.
    """
    from src.identity import schemas

    if signed is None or not verify(signed):
        return None
    try:
        body = celaut.Signed.Body.FromString(signed.body)
    except Exception:
        return None
    if not schemas.is_schema_of(body.context, cls.DESCRIPTOR.full_name):
        return None
    try:
        message = cls.FromString(body.content)
    except Exception:
        return None
    return Opened(bytes(body.signer).hex(), body, message)


def signer_hex(signed: celaut.Signed) -> Optional[str]:
    """The lowercase hexadecimal of the signer of ``signed``, with no check. None if absent."""
    try:
        signer = celaut.Signed.Body.FromString(signed.body).signer
    except Exception:
        return None
    return bytes(signer).hex() or None
