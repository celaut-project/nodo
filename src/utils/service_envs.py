"""Which environment variables a service asks for, and which a launch leaves out.

A service asks only for the names in ``Service.Container.environment_variables``,
each with its format (a ``Descriptor``) and a
description for a person.

A ``${NAME}`` placeholder in a ``Service.Network.formal`` (issue #385) is not a
request for the user/parent: it marks a key as open. The node does not resolve that
network until it has a value, and the instance may fill it later through
``Gateway.ResolveNetwork``. A value given with ``-e`` still replaces the
placeholder at launch. To make the user/parent give one, the author declares the
variable in the container too.

Nothing says which variables are mandatory, and the node does not guess: it asks
for every declared one, and the caller decides what to leave empty.
"""
from dataclasses import dataclass
from typing import Dict, List, Mapping, Tuple

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file, keyvalue


@dataclass(frozen=True)
class EnvSpec:
    name: str
    tags: Tuple[str, ...] = ()
    description: str = ""

    def to_json(self) -> Dict[str, object]:
        return {"name": self.name, "tags": list(self.tags), "description": self.description}


def env_specs(service: celaut.Service) -> List[EnvSpec]:
    """Every variable ``service`` declares in its container, in order. ``tags`` holds the
    label of the format (``descriptor_file.label``), or nothing. ``description`` says what
    the variable is for: a person reads it."""
    bibliography = descriptor_file.bibliography_of(service)
    specs = []
    descriptions = {entry.key: entry.description
                    for entry in service.container.environment_variables}
    for name, data_format in keyvalue.items(service.container.environment_variables):
        shown = descriptor_file.label(data_format, bibliography)
        specs.append(EnvSpec(name=name, tags=(shown,) if shown else (),
                             description=descriptions[name]))
    return specs


def missing_envs(specs: List[EnvSpec], envs: Mapping[str, str]) -> List[EnvSpec]:
    """The specs that ``envs`` gives no value for, in the order of ``specs``."""
    return [spec for spec in specs if spec.name not in envs]
