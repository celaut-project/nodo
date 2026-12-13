"""Trees of layers for tests: the root of an address or of a slot (``Uri.protocol``)."""
from protos import celaut_pb2
from src.utils import descriptor_file

_FILES = {"tcp", "udp", "tls", "http2", "grpc", "bee-rpc", "tor-onion-v3", "celaut-gateway"}


def layer(tag: str) -> celaut_pb2.Layer:
    """One layer: the file of the contract for a known tag, or a layer that no node knows."""
    if tag in _FILES:
        protocol = descriptor_file.load_message(f"protocols/address/{tag}.descriptor")
    else:
        from tests.bibliography_helper import descriptor_of
        protocol = descriptor_of(f"class=layer\nname={tag}", [tag])
    return celaut_pb2.Layer(protocol=protocol)


def transport_layers(*tags: str):
    """One root for each tag, in order."""
    return [layer(tag) for tag in tags]
