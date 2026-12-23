"""Build the networks and the slots of celaut.proto from the form of ``service.json``.

``Service.Network`` holds a domain (a ``Policy`` whose descriptor is a kind of network,
``contract/descriptors/networks/``) and a tree of layers. ``Service.Api.Slot`` holds a
tree of layers whose root is the transport. The tests give a tag, an optional formal of
``key=value`` lines and a stack of protocols, as ``service.json`` does, and these
functions give the messages that the packer writes for them
(``network_domain.from_service_json``, ``transport_stack.layers_of_stack``).
"""
from typing import Iterable, Optional

from protos import celaut_pb2 as celaut
from src.identity.transport_stack import layers_of_stack, transport_descriptor
from src.utils import network_domain


def _descriptor(protocol) -> celaut.Descriptor:
    if isinstance(protocol, str):
        return celaut.Descriptor(tags=[protocol])
    return celaut.Descriptor(tags=list(protocol.tags), prose=protocol.prose,
                             formal=list(protocol.formal))


def network(tag: str = "", formal: bytes = b"", protocol_stack: Iterable = (),
            tags: Optional[Iterable[str]] = None, prose: str = "",
            first_block: Optional[str] = None) -> celaut.Service.Network:
    """One network for one tag (``*``, ``pow:<chain>``, a host name, or a name)."""
    if tags is not None:
        tags = list(tags)
        if len(tags) != 1:
            raise ValueError(f"one network has one domain, and the tags are {tags}")
        tag = tags[0]
    if isinstance(formal, str):
        formal = formal.encode("utf-8")
    if first_block is None:
        first_block = network_domain.first_block_of(tag)
    result = celaut.Service.Network(
        domain=network_domain.from_service_json(tag, formal, first_block=first_block))
    stack_ = [_descriptor(p) for p in protocol_stack]
    if stack_:
        result.protocol.extend(layers_of_stack([transport_descriptor("tcp"), *stack_]))
    keys = network_domain.template_keys_of_value(result.domain.value)
    if keys:
        result.policies.append(network_domain.template_setting(keys))
    return result


def networks(*tags: str, formal: bytes = b"", protocol_stack: Iterable = ()):
    """One network for each tag, with the same formal and the same stack."""
    return [network(tag, formal=formal, protocol_stack=protocol_stack) for tag in tags]


def slot(port: int = 0, transport="tcp", protocol_stack: Iterable = (), **fields):
    """A slot whose tree is the transport with the stack as one path above it."""
    root = (transport_descriptor(transport) if isinstance(transport, str)
            else transport_descriptor(transport.tags[0]) if transport is not None and len(transport.tags)
            else None)
    stack = [_descriptor(p) for p in protocol_stack]
    result = celaut.Service.Api.Slot(port=port, **fields)
    result.protocol.extend(layers_of_stack(([root] if root is not None else []) + stack))
    return result


def names(network_, bibliography=None) -> list:
    """The local names of the domain of a network (the old tags)."""
    return network_domain.names_of(network_, bibliography)


def stack(protocols) -> list:
    """One path of layers for a list of protocols, from the bottom to the top."""
    return layers_of_stack([_descriptor(p) for p in protocols])
