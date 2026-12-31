"""The lists of a service that cannot have an entry two times (contract/celaut.proto, #1000).

A node refuses a service with two slots with one port, or with two entries with one name in
one directory. The order of a list has no meaning for a reader, so it is not checked.
"""
import os
from typing import Optional, Union

from google.protobuf.message import DecodeError

from protos import celaut_pb2 as celaut
from src.utils.container_filesystem import FilesystemNotStored, load_container_filesystem


class DuplicateEntry(ValueError):
    """A service has two entries where the contract permits one."""


def check_ports(slots, what: str = "The service") -> None:
    """Refuse two slots with one port."""
    seen = set()
    for slot in slots:
        if slot.port in seen:
            raise DuplicateEntry(f"{what} has two slots with the port {slot.port}.")
        seen.add(slot.port)


def check_names(filesystem: celaut.Service.Container.Filesystem, what: str = "The service",
                directory: str = "/") -> None:
    """Refuse two entries with one name in one directory of the tree, at any depth."""
    seen = set()
    for branch in filesystem.branch:
        if branch.name in seen:
            raise DuplicateEntry(
                f"{what} has two entries with the name {branch.name!r} in {directory!r}.")
        seen.add(branch.name)
        if branch.HasField("filesystem"):
            check_names(branch.filesystem, what, os.path.join(directory, branch.name))


def check_service(service: celaut.Service, what: str = "The service") -> None:
    """Raise :class:`DuplicateEntry` for a service that this node must refuse. The tree of a
    partial service is not on this node, so only its slots are checked."""
    check_ports(service.api.slot, what)
    try:
        filesystem = load_container_filesystem(service)
    except FilesystemNotStored:
        return
    check_names(filesystem, what)


def check_service_path(service_path: Union[str, os.PathLike],
                       what: Optional[str] = None) -> None:
    """:func:`check_service` of the service stored at ``service_path``."""
    from src.utils import descriptor_blocks

    try:
        check_service(descriptor_blocks.read_stored(service_path).message,
                      what or f"The service at {service_path}")
    except DecodeError:
        return  # The check of the encoding refuses bytes that do not parse.
