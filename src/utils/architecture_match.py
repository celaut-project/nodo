"""Which architecture a descriptor names: a match by its formal, never by its tags.

``contract/descriptors/architectures/REASON.md``: two architectures are one only if their
formals are equal. A node announces the formal of each architecture that it can run, also
the more general ones (``ANNOUNCED_FORMALS``), and a service declares one formal. So the
match is the equality of two formals (``descriptor_file.equal``). The tags of a descriptor
are labels for a person and do not take part.

The canonical tag of an architecture (``linux/amd64``, ``linux/arm64``) stays as the key of
what the node does with it: the guest kernel, the emulator, the benchmark scores and the
price. It is not read from the descriptor: it is the architecture of the formal that
matched.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence
from src.utils.formal_parts import parts_of
from src.utils.registry_errors import ServiceRegistryError

# The files of ``contract/descriptors/architectures/`` that a node of each canonical
# architecture announces, the most exact first (REASON.md of that folder: a node announces
# each architecture that it can run, also the more general ones).
ANNOUNCED_FORMALS: Dict[str, tuple] = {
    "linux/amd64": ("linux-amd64",),
    "linux/arm64": ("linux-arm64", "linux-arm64-any-page"),
}

_FORMALS: dict = {}


def formal_descriptor(name: str):
    """The ``Descriptor`` of the file ``architectures/<name>.descriptor``, read once (REASON 2.5)."""
    if name not in _FORMALS:
        from src.utils import descriptor_file

        _FORMALS[name] = descriptor_file.load_message(f"architectures/{name}.descriptor")
    return _FORMALS[name]


def descriptors_of(canonical: Optional[str]) -> List:
    """The descriptors that a node of the architecture ``canonical`` announces. Empty for an
    architecture that the contract does not describe."""
    return [formal_descriptor(name) for name in ANNOUNCED_FORMALS.get(canonical or "", ())]


def most_general_descriptor(canonical: str):
    """The descriptor of the most general architecture that a node of ``canonical`` announces
    (the last of ``ANNOUNCED_FORMALS``). A packer writes it: a service declares the most
    general architecture that its binaries need (REASON.md of the folder), and every node of
    this architecture announces it. Raises ``KeyError`` for one that the contract does not
    describe."""
    return formal_descriptor(ANNOUNCED_FORMALS[canonical][-1])


def canonical_of(architecture, bibliography: Optional[Sequence] = None) -> Optional[str]:
    """The canonical tag of the architecture whose formal is equal to the formal of
    ``architecture`` (a ``celaut.Descriptor``), or None.

    ``bibliography`` is the one of the message that holds ``architecture``; None means catalog
    form, as in ``descriptor_file.equal``. A formal that the node cannot read, or that no
    architecture of the contract has, is None: this node does not know it, so it does not run it.
    A text of a service outline that cannot be read raises ``ServiceRegistryError``.
    """
    from src.utils import descriptor_file

    if architecture is None or not len(parts_of(architecture)):
        return None
    for canonical, names in ANNOUNCED_FORMALS.items():
        for name in names:
            try:
                if descriptor_file.equal(architecture, bibliography, formal_descriptor(name), None):
                    return canonical
            except ServiceRegistryError:
                # A text of a stored service is not readable now: the node does not know
                # the architecture, and does not decide that it has none.
                raise
            except Exception:
                return None
    return None


def canonical_of_service(service) -> Optional[str]:
    """:func:`canonical_of` for ``service.container.architecture``, in the bibliography of the service."""
    from src.utils import descriptor_file

    return canonical_of(service.container.architecture, descriptor_file.bibliography_of(service))
