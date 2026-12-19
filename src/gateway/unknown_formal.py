"""The details of a refusal for formals that this node does not know (#738).

The layer ``celaut-gateway`` gives the rule (key ``error.unknown_formal``): the status of
the refusal has the trailer ``grpc-status-details-bin``, a ``google.rpc.Status`` whose
details are one ``google.protobuf.Any`` for each formal that the node does not know, with
the ``type_url`` ``type.googleapis.com/celaut.Descriptor`` and the serialized
``Descriptor`` as value.
"""
from typing import Iterable

import grpc
from google.protobuf import any_pb2

DETAILS_KEY = "grpc-status-details-bin"
CODE = grpc.StatusCode.FAILED_PRECONDITION


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _field(number: int, payload: bytes) -> bytes:
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def status_details(code: grpc.StatusCode, message: str, descriptors: Iterable) -> bytes:
    """The bytes of the ``google.rpc.Status``: code (1), message (2), details (3).

    The package of ``google.rpc`` is not a dependency of the node, so the three fields
    are written here. Each detail is an ``Any`` of one ``celaut.Descriptor``.
    """
    out = b""
    if code.value[0]:
        out += _varint(1 << 3) + _varint(code.value[0])
    if message:
        out += _field(2, message.encode("utf-8"))
    for descriptor in descriptors:
        detail = any_pb2.Any()
        detail.Pack(descriptor)
        out += _field(3, detail.SerializeToString())
    return out


def refuse(context, message: str, descriptors: Iterable) -> None:
    """Abort the call with ``message`` and the details of the unknown ``descriptors``."""
    context.set_trailing_metadata(((DETAILS_KEY, status_details(CODE, message, descriptors)),))
    context.abort(CODE, message)
