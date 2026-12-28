"""The configuration file: where the node writes the ConfigurationFile of an instance (#712).

A service that has the setting ``config-file`` (the policy
``policies/container_init/config-file`` in ``Service.Container.Init.policies``) gets the
``ConfigurationFile`` of its instance in a file. The value of the setting is the path of the
file. A service with no setting gets no file. There is no default: the packer writes the
setting only when the author asks for it.

The format of the file is not in ``Service.schema`` (that is the schema of the message
``Service``). The formal of the setting gives it.
"""
from __future__ import annotations

from typing import Any, Optional

from protos import celaut_pb2
from src.utils import descriptor_file, policies

#: The key of ``service.json`` that asks for the setting: ``true``. No key, or ``false``,
#: writes no setting.
JSON_KEY = "config_file"

#: The value that the packer writes. The author does not choose the path.
PATH = "/__config__"


def policy() -> celaut_pb2.Policy:
    """The setting ``config-file``, with the value ``PATH``."""
    return policies.make(policies.CONFIG_FILE, PATH.encode("utf-8"))


def setting_from_json(value: Any) -> Optional[celaut_pb2.Policy]:
    """The setting that ``service.json`` asks for, or None for no setting.

    No key (``value`` is None) and ``false`` give None: there is no default. ``true``
    gives the setting. The packer refuses any other value.
    """
    if value is None or value is False:
        return None
    if value is True:
        return policy()
    raise ValueError(
        f"service.json '{JSON_KEY}' must be true, to ask for the configuration file, or false."
    )


def path_of_policies(settings, bibliography=None) -> Optional[str]:
    """The path that the setting ``config-file`` gives in a list of policies (the
    ``Init.policies`` of a service or of a ``pack.Service``), or None if the list has no such
    setting. Raises ``ValueError`` if the value is not a path. ``bibliography`` is the one of
    the artifact that holds the list, or ``None`` for catalog form."""
    for setting in settings:
        if policies.is_setting(setting, policies.CONFIG_FILE, bibliography):
            return policies.parse_path_value(setting.value)
    return None


def path_of(service: Optional[celaut_pb2.Service]) -> Optional[str]:
    """The path that the setting ``config-file`` of ``service`` gives, or None if it has no
    setting. None, or anything that is not a service, has none. Raises ``ValueError`` if
    the value is not a path: a node refuses that service (``policies.check_list``)."""
    # A Service, or the outline of a stored one (utils.ServiceOutline).
    if not isinstance(getattr(service, "container", None), celaut_pb2.Service.Container):
        return None
    return path_of_policies(service.container.init.policies, descriptor_file.bibliography_of(service))


def is_entry(filesystem: celaut_pb2.Service.Container.Filesystem, path: str) -> bool:
    """Whether ``path`` (``/`` and then names) is an entry of the filesystem: a file, a link,
    a device or a directory, at any depth."""
    names = path.split("/")[1:]
    tree = filesystem
    for position, name in enumerate(names):
        branch = next((b for b in tree.branch if b.name == name), None)
        if branch is None:
            return False
        if position == len(names) - 1:
            return True
        if not branch.HasField("filesystem"):
            return False        # a file or a link: nothing is below it
        tree = branch.filesystem
    return False


def reject_entry(path: Optional[str], filesystem: celaut_pb2.Service.Container.Filesystem) -> None:
    """Raise ``ValueError`` if ``path`` is already an entry of ``filesystem``: the formal of
    the setting says that the node refuses the service (line ``refuse``). No path, no check."""
    if path is not None and is_entry(filesystem, path):
        raise ValueError(
            f"the setting config-file gives the path '{path}', and it is already an entry of "
            f"the filesystem of the service"
        )
