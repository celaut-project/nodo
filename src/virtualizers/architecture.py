from __future__ import annotations
from typing import Optional
from protos import celaut_pb2
from src.utils.architecture_match import canonical_of_service
from src.utils.architectures import SUPPORTED_ARCHITECTURES
from src.utils.node_failure import NodeFailure

# The canonical tags of the architectures that this node can run.
_SUPPORTED = {arch_list[0] for arch_list in SUPPORTED_ARCHITECTURES}


def get_arch_tag(service: celaut_pb2.Service) -> Optional[str]:
    """The canonical tag of the architecture of ``service``, if this node runs it.

    The architecture is matched by its formal (``architecture_match.canonical_of``), not by
    its tags. None if the formal is not one that this node runs.
    """
    arch = canonical_of_service(service)
    return arch if arch in _SUPPORTED else None


def check_supported_architecture(service: celaut_pb2.Service) -> bool:
    """
    Returns True if the architecture of the service is one that this node runs.
    """
    return get_arch_tag(service) is not None


class UnsupportedArchitectureException(Exception):
    """
    Exception raised when the architecture is not supported.
    """
    def __init__(self, arch: Optional[str]):
        canonical_list = [lst[0] for lst in SUPPORTED_ARCHITECTURES]
        self.message = (
            f"Unsupported architecture '{arch}'.\n"
            f"Supported architectures: {canonical_list}."
        )
        super().__init__(self.message)


class NoUsableBackend(UnsupportedArchitectureException, NodeFailure):
    """This node declares that it runs the architecture, and it cannot start it now."""
