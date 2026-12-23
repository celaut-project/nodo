"""Give a message that a test built in catalog form the bibliography that a stored one has.

A node reads the descriptors of a service through ``Service.bibliography``. A test often
builds a service with the helpers of the contract (``quantities.resource``,
``policies.make``, ``network_domain.domain``). These helpers write catalog form: a reference
indexes the files of the contract. ``with_bibliography`` writes the bibliography and
rewrites the references, as the packer does.
"""
from protos import celaut_pb2 as celaut
from src.utils import descriptor_file


def with_bibliography(message, *more):
    """Write ``message.bibliography`` for ``message`` and the messages in ``more``.

    ``more`` are parts that the test holds apart (for example a root filesystem). Returns
    ``message``.
    """
    del message.bibliography[:]
    message.bibliography.extend(descriptor_file.message_bibliography([message, *more]))
    return message


def descriptor_of(formal=b"", tags=()):
    """A ``celaut.Descriptor`` in catalog form for the authoring text ``formal``.

    An id in the text (``type:digest``) of a file of the contract becomes a reference. Other
    text stays text. An empty ``formal`` gives a descriptor with no parts.
    """
    if isinstance(formal, str):
        formal = formal.encode("utf-8")
    return descriptor_file.as_message(descriptor_file.DescriptorFile(list(tags), "", bytes(formal)))


def formal_of(descriptor) -> bytes:
    """The authoring text of the formal of ``descriptor`` (catalog form). For a test."""
    return descriptor_file.formal_text(descriptor)


def store_peer_uris(manager, peer, peer_id, **kwargs):
    """``manager._store_peer_uris`` for a ``Peer`` that a test built in catalog form.

    Gives the bibliography that a stored announcement has. The references of ``peer`` change
    to indexes into it.
    """
    return manager._store_peer_uris(peer, peer_id, descriptor_file.message_bibliography([peer]), **kwargs)


def reversed_bibliography(message):
    """A copy of ``message`` with its bibliography in the opposite order.

    The copy has the same meaning. The files are sorted in ``descriptor_file.files()`` and a
    bibliography of this node is a post-order, so this order is not one of the two."""
    out = type(message)()
    out.CopyFrom(message)
    last = len(out.bibliography) - 1
    entries = list(reversed(message.bibliography))
    del out.bibliography[:]
    out.bibliography.extend(entries)
    for descriptor in [*descriptor_file.descriptor_places(out), *out.bibliography]:
        for part in descriptor.formal:
            if part.WhichOneof("part") == "ref":
                part.ref = last - part.ref
    return out


def broken(message):
    """``(name, message)`` for a copy with a reference out of range and a copy with a cycle."""
    far, cycle = type(message)(), type(message)()
    for copy in (far, cycle):
        copy.CopyFrom(message)
    next(p for d in descriptor_file.descriptor_places(far) for p in d.formal
         if p.WhichOneof("part") == "ref").ref = len(far.bibliography)
    size = len(cycle.bibliography)
    cycle.bibliography.add().formal.add().ref = size + 1
    cycle.bibliography.add().formal.add().ref = size
    return ("out of range", far), ("cycle", cycle)


def parsed(message, client_id=""):
    """A stand-in for ``client_gate.parse_with_client_skipping`` that read ``message`` and a
    ``Client`` with ``client_id``."""
    def read(*args, **kwargs):
        yield from ()
        return message, client_id
    return read


def stored_instance(instance, extras=()) -> bytes:
    """The bytes that a reader of the column ``serialized_instance`` gets for ``instance``, an
    ``Instance`` in catalog form."""
    stored = celaut.ServiceInstance(instance=instance)
    stored.bibliography.extend(descriptor_file.message_bibliography([stored], extras=extras))
    return stored.SerializeToString()


def _descriptors(message):
    """Each ``celaut.Descriptor`` of ``message``: at its places, and in its bibliographies."""
    from google.protobuf.message import Message
    if isinstance(message, celaut.Descriptor):
        yield message
        return
    for field, value in message.ListFields():
        if field.type != field.TYPE_MESSAGE:
            continue
        for child in (value if not isinstance(value, Message) else [value]):
            yield from _descriptors(child)


def without_labels(message):
    """A copy of ``message`` with no tag and no prose in any descriptor."""
    out = type(message)()
    out.CopyFrom(message)
    for descriptor in _descriptors(out):
        descriptor.ClearField("tags")
        descriptor.ClearField("prose")
    return out


def with_false_labels(message, tag="false-tag"):
    """A copy of ``message`` where each descriptor has only the tag ``tag``, and a prose that
    is not its own."""
    out = without_labels(message)
    for descriptor in _descriptors(out):
        descriptor.tags.append(tag)
        descriptor.prose = "This text is not true."
    return out
