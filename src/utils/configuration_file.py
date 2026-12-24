"""
Helpers to build and write a service `__config__` (celaut.ConfigurationFile).

These used to live in src/virtualizers/docker/set_container_config.py. They are
not Docker-specific (the Docker-specific `set_config`, which `docker cp`-ed the
file into a container, stayed with the now-removed Docker virtualizer). They are
used by the `ggconf` dev command, so they live in a neutral util module.
"""
from __future__ import annotations
from typing import List, Optional

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file
from src.gateway.utils import generate_node_peer_info, peer_gateway_instance
from src.utils import logger as log
from src.utils.config import ConfigManager

env_manager = ConfigManager()

# Network interface advertised as the local gateway in the generated config.
# Defaults to the Cloud Hypervisor bridge.
GATEWAY_NETWORK = env_manager.get("virtualizers.ch.NETWORK_BRIDGE_NAME", "nodo-br-ch")


def get_config(
    config: Optional[celaut.Configuration],
    network_resolution: List[celaut.ConfigurationFile.NetworkResolution] = [],
) -> celaut.ConfigurationFile:
    """The file for a service under development. The node gives no resources to it, so the
    file has no ``initial_resources``."""
    __config__ = celaut.ConfigurationFile()

    # The digest form of the setting ``config-file``, as in a launch: each part goes to it
    # before it goes in the file, so no bibliography is copied.
    local_peer = generate_node_peer_info(network=GATEWAY_NETWORK)
    __config__.gateway.CopyFrom(descriptor_file.digest_form(peer_gateway_instance(local_peer)))

    if config:
        __config__.config.CopyFrom(descriptor_file.digest_form(config))

    __config__.network_resolution.extend(map(descriptor_file.digest_form, network_resolution))
    log.LOGGER(f"Configuration file generated: \n {__config__}")
    return __config__


def write_config(path: str, config: celaut.ConfigurationFile):
    with open(f"{path}/__config__", "wb") as file:
        file.write(config.SerializeToString())
