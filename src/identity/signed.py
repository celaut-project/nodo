"""The Signed envelope: one form for every signed message of the contract (REASON 6.2).

A party signs the exact bytes of a serialized ``Signed.Body``. A reader verifies those
bytes as they came, and never serializes the body again.
"""
from __future__ import annotations

from typing import List, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519
from google.protobuf.descriptor import FieldDescriptor

from protos import celaut_pb2 as celaut
from src.identity.node_identity import (
    get_identity_mnemonic,
    get_node_public_key_hex,
    normalize_public_key_hex,
    _cached_keypair,
)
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


def wrap(content, context: celaut.Descriptor) -> Optional[celaut.Signed]:
    """Sign ``content`` as a ``Signed``. None if this node has no identity key."""
    hex_key = get_node_public_key_hex()
    mnemonic = get_identity_mnemonic()
    if not hex_key or not mnemonic:
        return None
    scheme = signature_scheme()
    formals = [bytes(context.formal), bytes(scheme.formal)]
    formals.extend(bytes(d.formal) for d in descriptors_in(content) if d.formal)
    try:
        bibliography = descriptor_file.bibliography_messages(formals)
    except KeyError:
        bibliography = []
    body = celaut.Signed.Body(
        context=context,
        signer=bytes.fromhex(hex_key),
        scheme=scheme,
        content=content.SerializeToString(),
        bibliography=bibliography,
    )
    body_bytes = body.SerializeToString()
    signature = _cached_keypair(mnemonic)[1].sign(body_bytes)
    return celaut.Signed(body=body_bytes, signature=signature)


def verify(signed: celaut.Signed) -> bool:
    """True if ``signed.signature`` verifies over ``signed.body`` with the body signer."""
    if not signed.body or not signed.signature:
        return False
    try:
        body = celaut.Signed.Body.FromString(signed.body)
    except Exception:
        return False
    if not body.signer:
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
