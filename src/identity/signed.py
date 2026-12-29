"""The Signed envelope: one form for every signed message of the contract (REASON 6.2).

A party signs the exact bytes of a serialized ``Signed.Body``. A reader verifies those
bytes as they came, and never serializes the body again.
"""
from __future__ import annotations

from typing import List, NamedTuple, Optional

from google.protobuf.descriptor import FieldDescriptor

from protos import celaut_pb2 as celaut
from src.identity import node_identity, schemes
from src.identity.node_identity import normalize_public_key_hex
from src.utils import descriptor_blocks, descriptor_file, formal_parts
from src.utils.received_signed import ReceivedSigned

# The file of the scheme ed25519, which keeps the same bytes and the same ids.
ED25519_REL = schemes.get(schemes.ED25519).descriptor_rel


def signature_scheme(signer: Optional[bytes] = None) -> celaut.Descriptor:
    """The signature scheme of the key ``signer`` (raw bytes), read from ``contract/descriptors/``.

    The size of a key says its scheme. Without ``signer``, it is the scheme of this node
    (``identity.SCHEME``). A key of a size that no scheme has reads as the default scheme,
    which then does not verify it.
    """
    if signer is None:
        scheme = schemes.own()
    else:
        scheme = schemes.of_public_key(bytes(signer)) or schemes.get(schemes.DEFAULT_SCHEME)
    return schemes.descriptor_of(scheme)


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


def _copy(message):
    """A copy of ``message``, so that the caller's message does not change."""
    out = type(message)()
    out.CopyFrom(message)
    return out


def signed_bibliography(messages, extras=()) -> List[celaut.Descriptor]:
    """The bibliography that this node writes in a ``Signed.Body``.

    ``messages`` hold descriptors in catalog form (``src/utils/descriptor_file.py``). This
    function writes into each reference of these descriptors the index of its entry in
    the result, so give it copies. The result has each descriptor of ``contract/descriptors/``
    that they name, at any depth, with the documents, and each descriptor of ``extras`` that
    they reach, one time each (REASON 2.9). The order is a post-order of the graph, so the
    same descriptors give the same bibliography. The order has no meaning for a reader.
    """
    return list(descriptor_file.message_bibliography(list(messages), extras=extras))


def body_for(content, signer: bytes,
             context: Optional[celaut.Descriptor] = None) -> celaut.Signed.Body:
    """The ``Signed.Body`` of ``content`` by the key ``signer`` (raw bytes), before it
    is signed.

    ``context`` is the schema of the content. Absent, it is the schema of the type of
    ``content`` (``src/identity/schemas.py``). The context, the scheme and each ``Descriptor``
    in the content are in catalog form. The body holds them with the references of its own
    bibliography, which holds each descriptor that they name (:func:`signed_bibliography`).
    ``content`` does not change: the body holds a serialized copy of it.
    """
    body, content, extras = body_parts(content, signer, context)
    body.bibliography.extend(signed_bibliography([body, content], extras))
    body.content = content.SerializeToString()
    return body


def body_parts(content, signer: bytes, context: Optional[celaut.Descriptor] = None) -> tuple:
    """What :func:`body_for` starts with: ``(body, content, extras)``. ``body`` has no
    bibliography and no content yet, ``content`` is a copy, and ``extras`` are the documents
    of its schema."""
    from src.identity import schemas
    if context is None:
        context = schemas.of_message(content)
    try:
        # The documents of the schema of the content, if the context names them.
        extras = schemas.documents(content.DESCRIPTOR.full_name)
    except KeyError:
        extras = []
    body = celaut.Signed.Body(context=context, signer=bytes(signer), scheme=signature_scheme(signer))
    return body, _copy(content), extras


def body_of(content, context: Optional[celaut.Descriptor] = None) -> Optional[celaut.Signed.Body]:
    """The ``Signed.Body`` of ``content`` by this node (:func:`body_for`). None if this
    node has no identity key."""
    # Through the module: a test, or a reload of the configuration, changes the key there.
    hex_key = node_identity.get_node_public_key_hex()
    if not hex_key or not node_identity.get_identity_mnemonic():
        return None
    return body_for(content, bytes.fromhex(hex_key), context)


def public_bytes(private_key) -> bytes:
    """The raw bytes of the public key of ``private_key``: the signer of a body."""
    from cryptography.hazmat.primitives import serialization
    return private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def wrap_with(content, private_key,
              context: Optional[celaut.Descriptor] = None) -> celaut.Signed:
    """Sign ``content`` with ``private_key`` as a ``Signed``: for a key that is not read
    from the configuration of the node (a test, or a cached key). The scheme is the one
    of the key."""
    signer = public_bytes(private_key)
    scheme = schemes.of_public_key(signer)
    if scheme is None:
        raise ValueError("The key has the size of no signature scheme that this node knows.")
    body = body_for(content, signer, context).SerializeToString()
    return celaut.Signed(body=body, signature=scheme.sign(private_key, body))


def sign_body(body_bytes: bytes) -> Optional[celaut.Signed]:
    """A ``Signed`` of the exact bytes ``body_bytes``. None if this node has no identity key."""
    mnemonic = node_identity.get_identity_mnemonic()
    if not mnemonic:
        return None
    signature = schemes.own().sign(node_identity._cached_keypair(mnemonic)[1], bytes(body_bytes))
    return celaut.Signed(body=bytes(body_bytes), signature=signature)


def wrap(content, context: Optional[celaut.Descriptor] = None) -> Optional[celaut.Signed]:
    """Sign ``content`` as a ``Signed`` (:func:`body_of`). None if this node has no identity key."""
    body = body_of(content, context)
    if body is None:
        return None
    raw = body.SerializeToString()
    # The message has the bibliography too. Release it before the Signed copies ``raw``.
    del body
    return sign_body(raw)


def wrap_blocks(content, context: Optional[celaut.Descriptor] = None):
    """:func:`wrap` with no text of a block in memory: a
    ``descriptor_blocks.SignedBlocks``, whose ``Signed`` has the same bytes. None if this
    node has no identity key."""
    hex_key = node_identity.get_node_public_key_hex()
    mnemonic = node_identity.get_identity_mnemonic()
    if not hex_key or not mnemonic:
        return None
    private_key = node_identity._cached_keypair(mnemonic)[1]
    return descriptor_blocks.sign_blocks(
        _copy(content), bytes.fromhex(hex_key), context,
        lambda body: schemes.own().sign(private_key, body))


def scheme_of(scheme: celaut.Descriptor, bibliography=()) -> Optional[schemes.Scheme]:
    """The scheme that ``scheme`` is, if this node accepts it (``identity.ACCEPT_SCHEMES``), else None.

    ``bibliography`` is the bibliography of the artifact that holds ``scheme``
    (``Signed.Body.bibliography``). The default is empty: a scheme that has a reference is
    then unknown, as no entry stands in its place. ``None`` says that ``scheme`` is in
    catalog form, as :func:`signature_scheme` gives it.
    """
    found = schemes.of_descriptor(scheme, bibliography)
    return found if schemes.is_accepted(found) else None


def knows_scheme(scheme: celaut.Descriptor, bibliography=()) -> bool:
    """True if this node can verify ``scheme``: it is equal to a scheme of the table of
    :mod:`schemes` by structure, and the node accepts it (:func:`scheme_of`)."""
    return scheme_of(scheme, bibliography) is not None


def verified_body(signed: celaut.Signed) -> Optional[celaut.Signed.Body]:
    """The parsed body of ``signed`` if :func:`verify` accepts ``signed``, else None.

    A caller that needs the body after the check uses this function. It reads
    ``signed.body`` one time and parses it one time. Each of these makes a copy of the body,
    with its bibliography.
    """
    raw = signed.body
    if not raw or not signed.signature:
        return None
    try:
        body = celaut.Signed.Body.FromString(raw)
    except Exception:
        return None
    return body if _verifies(body, body.bibliography, signed.signature, raw) else None


def _verifies(body: celaut.Signed.Body, bibliography, signature: bytes, raw) -> bool:
    """True if ``signature`` is the one of the signer of ``body`` over ``raw``, the bytes
    from which ``body`` was read. ``bibliography`` is the one of ``body``."""
    if not body.signer:
        return False
    scheme = scheme_of(body.scheme, bibliography)
    if scheme is None:
        return False
    public_key_hex = body.signer.hex()
    if normalize_public_key_hex(public_key_hex) != public_key_hex:
        return False
    return scheme.verify(bytes(body.signer), bytes(signature), raw)


def verify(signed: celaut.Signed) -> bool:
    """True if ``signed.signature`` verifies over ``signed.body`` with the body signer.

    A scheme that this node does not know or does not accept, or an empty formal of the
    scheme, reads as not signed (``Signed.Signature``). The signer must have the size of a
    key of that scheme. ``signed`` can be a ``received_signed.ReceivedSigned``.
    """
    if isinstance(signed, ReceivedSigned):
        parsed = signed.parsed()
        if parsed is None or not signed.signature:
            return False
        with signed.body_bytes() as raw:
            return bool(len(raw)) and _verifies(
                parsed.body, parsed.bibliography, signed.signature, raw)
    return verified_body(signed) is not None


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
    body: Optional[celaut.Signed.Body]
    content: object


def open_signed(signed: celaut.Signed, cls) -> Optional[Opened]:
    """The content of ``signed`` as a ``cls``, or None.

    None if the signature does not verify, if the context is not the schema of ``cls``
    that this node knows (``Signed.Body.context``), or if the content does not parse.
    None too if a reference of a descriptor has no entry, if the references have a cycle,
    or if a formal is not in normal form (REASON 2.9). The reader needs the bibliography to
    compare the context, so a body with a wrong bibliography is refused.

    ``signed`` can be a ``received_signed.ReceivedSigned``, with the same checks. The
    result then has no body (``Opened.body`` is None): read its bibliography with
    ``ReceivedSigned.parsed``.
    """
    if isinstance(signed, ReceivedSigned):
        return _open_received(signed, cls)
    body = None if signed is None else verified_body(signed)
    if body is None:
        return None
    message = _content_of_body(body, body.bibliography, cls)
    return None if message is None else Opened(bytes(body.signer).hex(), body, message)


def _open_received(signed: ReceivedSigned, cls) -> Optional[Opened]:
    if not verify(signed):
        return None
    parsed = signed.parsed()
    message = _content_of_body(parsed.body, parsed.bibliography, cls)
    return None if message is None else Opened(bytes(parsed.body.signer).hex(), None, message)


def _content_of_body(body: celaut.Signed.Body, bibliography, cls):
    """The content of the verified ``body`` as a ``cls``, or None (:func:`open_signed`)."""
    from src.identity import schemas

    if not schemas.is_schema_of(body.context, cls.DESCRIPTOR.full_name, bibliography):
        return None
    try:
        message = cls.FromString(body.content)
    except Exception:
        return None
    try:
        # The references of each descriptor must name an entry, and the entries must be an
        # acyclic graph in normal form (REASON 2.9).
        formal_parts.validate(
            [body.context, body.scheme] + descriptors_in(message), bibliography)
    except formal_parts.FormalPartsError:
        return None
    return message


def signer_hex(signed: celaut.Signed) -> Optional[str]:
    """The lowercase hexadecimal of the signer of ``signed``, with no check. None if absent."""
    try:
        signer = celaut.Signed.Body.FromString(signed.body).signer
    except Exception:
        return None
    return bytes(signer).hex() or None
