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
from src.utils import policies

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
