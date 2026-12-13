"""Give a message that a test built in catalog form the bibliography that a stored one has.

A node reads the descriptors of a service through ``Service.bibliography``. A test often
builds a service with the helpers of the contract (``quantities.resource``,
``policies.make``, ``network_domain.domain``). These helpers write catalog form: a reference
indexes the files of the contract. ``with_bibliography`` writes the bibliography and
rewrites the references, as the packer does.
"""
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
