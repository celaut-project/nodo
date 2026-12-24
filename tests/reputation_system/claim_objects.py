"""The objects of the claims of the tests (#791): descriptors with one text part, and
the local hash of each."""
from protos import celaut_pb2
from src.utils import descriptor_file


def descriptor(name: str) -> celaut_pb2.Descriptor:
    return celaut_pb2.Descriptor(parts=[celaut_pb2.Descriptor.Part(text=f"name={name}".encode())])


def key(name: str) -> str:
    return descriptor_file.local_hash(descriptor(name), [])


def pair(first: str, second: str) -> bytes:
    """The object of a claim about the descriptors of the names ``first`` and ``second``."""
    return celaut_pb2.DescriptorPair(
        first=descriptor(first), second=descriptor(second)).SerializeToString()
