"""The architecture of a test service, as a node reads it: by formal (rule 5.3 of the contract).

A test that needs a service that this node can run writes the formal of the architecture,
not a tag. ``descriptor(name)`` is the descriptor of ``architectures/<name>.descriptor``.
"""
from src.utils import architecture_match

AMD64 = "linux/amd64"
ARM64 = "linux/arm64"


def descriptor(canonical: str, exact: bool = False):
    """A copy of the descriptor that a service of ``canonical`` declares: the most general one,
    or with ``exact`` the most exact one that a node announces."""
    source = (architecture_match.descriptors_of(canonical)[0] if exact
              else architecture_match.most_general_descriptor(canonical))
    copy = type(source)()
    copy.CopyFrom(source)
    return copy


def set_architecture(holder, canonical: str, exact: bool = False) -> None:
    """Write the formal of ``canonical`` in ``holder.architecture`` (a Container, or an
    ArchitectureResources)."""
    holder.architecture.CopyFrom(descriptor(canonical, exact))
