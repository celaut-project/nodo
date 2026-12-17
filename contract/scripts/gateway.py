"""Write the descriptor of the layer celaut-gateway from celaut.proto.

The file is ``contract/descriptors/protocols/address/celaut-gateway.descriptor``. This
module is only for the generation of that file: the node reads the file and does not use
this module. Run it from the root of the repository after each change to
``contract/celaut.proto`` or to ``celaut-gateway.head``, also after a change to a
comment only: ``python -m contract.scripts.gateway``. ``bash/generate_protos.sh`` runs
it. ``tests/test_gateway_descriptor.py`` checks that the file holds what this module
writes.

The descriptor has two sources:

- ``celaut-gateway.head``, written by hand, in the format of a descriptor file: the tags,
  the start of the prose, and the lines of the formal that celaut.proto does not give
  (the bee-rpc indices and the authentication of each RPC, the hash types of the id of a
  service). The head holds no id: it names a descriptor file by its path, as
  ``{file:<path>}``, and this module writes the id of the file.
- The files of the contract: the line ``class`` (the class descriptor of the folder). The
  descriptor has no line ``refs`` from the script for the lexicons of the class descriptor
  (``technical-english-core`` and ``celaut-core``): the class descriptor names them
  (``classes/REASON.md``). The head gives the line ``refs`` with the lexicons of the
  domains that the class descriptor does not name (the codes of gRPC, TLS, and so on).
- ``celaut.proto``, compiled with its comments (``--include_source_info``):
  - ``schema.<message>``: the fields of each message (``src/identity/protocol_schema.py``).
  - ``schema.<message>.doc``, ``schema.<message>.<number>.doc``, ``service.doc`` and
    ``rpc.<method>.doc``: the leading comment of each message, field, service and RPC
    (the comment immediately above it), in one line.
  - The prose gets each detached comment (a blank line between it and the next element)
    that is not a banner, in the order of the file. A banner is a comment that starts
    with a line of dashes: it is a section header. A banner just before a detached
    comment, in the same place, is the heading of that comment. Other banners are not
    in the descriptor.
"""
import os
import re
import subprocess
import sys
import tempfile
from typing import Dict, List, Tuple

from google.protobuf import descriptor_pb2, descriptor_pool

from src.identity.protocol_schema import _messages, schema_pairs
from src.utils import descriptor_file as df

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACT = os.path.dirname(HERE)
PROTO = "celaut.proto"
HEAD = os.path.join(HERE, "celaut-gateway.head")
PATH = os.path.join(df.ROOT, "protocols", "address", "celaut-gateway" + df.SUFFIX)
SERVICE = "Gateway"
_FILE_REF = re.compile(r"\{file:([^{}]+)\}")

# Field numbers in descriptor.proto, which make the paths of SourceCodeInfo.Location.
_FILE_MESSAGE_TYPE = 4
_FILE_SERVICE = 6
_MESSAGE_FIELD = 2
_MESSAGE_NESTED_TYPE = 3
_SERVICE_METHOD = 2


class GatewayDescriptorError(ValueError):
    """celaut.proto and celaut-gateway.head do not agree."""


def compile_proto() -> descriptor_pb2.FileDescriptorSet:
    """celaut.proto and its imports, with the comments of the source."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "celaut.binpb")
        subprocess.run(
            [sys.executable, "-m", "grpc_tools.protoc", f"-I{CONTRACT}",
             "--include_imports", "--include_source_info",
             f"--descriptor_set_out={out}", os.path.join(CONTRACT, PROTO),
             "--experimental_allow_proto3_optional"],
            check=True,
        )
        files = descriptor_pb2.FileDescriptorSet()
        with open(out, "rb") as f:
            files.ParseFromString(f.read())
    return files


def _one_line(comment: str) -> str:
    """A comment as one line: the margins of ``//`` and the line breaks removed."""
    return re.sub(r"\s+", " ", comment).strip()


def _is_rule(line: str) -> bool:
    return re.fullmatch(r"\s*-{3,}\s*", line) is not None


def _is_banner(comment: str) -> bool:
    lines = comment.splitlines()
    return bool(lines) and _is_rule(lines[0])


def _block(comment: str) -> str:
    """A detached comment as text, with its line breaks and its lists."""
    lines = [line[1:] if line.startswith(" ") else line for line in comment.splitlines()]
    return "\n".join(line.rstrip() for line in lines).strip()


def _heading(banner: str) -> str:
    lines = [_one_line(line) for line in banner.splitlines() if not _is_rule(line)]
    lines = [line for line in lines if line]
    if not lines:
        return ""
    return ". ".join(filter(None, [lines[0], " ".join(lines[1:])]))


def general_prose(file: descriptor_pb2.FileDescriptorProto) -> str:
    """The detached comments that are not banners, each with its heading."""
    places = sorted(
        (loc for loc in file.source_code_info.location if loc.leading_detached_comments),
        key=lambda loc: tuple(loc.span),
    )
    blocks: List[str] = []
    for location in places:
        heading = ""
        for comment in location.leading_detached_comments:
            if _is_banner(comment):
                heading = _heading(comment)
                continue
            text = _block(comment)
            if text:
                blocks.append(f"{heading}\n\n{text}" if heading else text)
            heading = ""
    return "\n\n".join(blocks)


def doc_pairs(file: descriptor_pb2.FileDescriptorProto) -> Dict[str, str]:
    """The ``.doc`` keys: the leading comment of each message, field, service and RPC."""
    comments = {
        tuple(loc.path): _one_line(loc.leading_comments)
        for loc in file.source_code_info.location
        if loc.leading_comments.strip()
    }
    pairs: Dict[str, str] = {}

    def walk(messages, prefix: str, path: Tuple[int, ...], kind: int) -> None:
        for i, message in enumerate(messages):
            name = f"{prefix}.{message.name}"
            message_path = path + (kind, i)
            if message_path in comments:
                pairs[f"schema.{name}.doc"] = comments[message_path]
            for j, field in enumerate(message.field):
                field_path = message_path + (_MESSAGE_FIELD, j)
                if field_path in comments:
                    pairs[f"schema.{name}.{field.number}.doc"] = comments[field_path]
            walk(message.nested_type, name, message_path, _MESSAGE_NESTED_TYPE)

    walk(file.message_type, file.package, (), _FILE_MESSAGE_TYPE)
    for s, service in enumerate(file.service):
        if service.name != SERVICE:
            continue
        if (_FILE_SERVICE, s) in comments:
            pairs["service.doc"] = comments[(_FILE_SERVICE, s)]
        for m, method in enumerate(service.method):
            path = (_FILE_SERVICE, s, _SERVICE_METHOD, m)
            if path in comments:
                pairs[f"rpc.{method.name}.doc"] = comments[path]
    return pairs


def _head_pairs(formal: bytes) -> Dict[str, str]:
    pairs: Dict[str, str] = {}
    for line in formal.decode("utf-8").split("\n"):
        key, sep, value = line.partition("=")
        if not sep or key in pairs:
            raise GatewayDescriptorError(f"{HEAD}: not one key=value line: {line!r}")
        pairs[key] = value
    return pairs


def _check_rpcs(head: Dict[str, str], service, known_types: set) -> None:
    """Each RPC of the service has one rpc.<method> line, and each type is known."""
    declared = {k[len("rpc."):] for k in head if k.startswith("rpc.")}
    served = {method.name for method in service.methods}
    if declared != served:
        raise GatewayDescriptorError(
            f"{HEAD} and {PROTO} do not give the same RPCs: only in the head "
            f"{sorted(declared - served)}, only in the proto {sorted(served - declared)}."
        )
    for method in sorted(served):
        value = head[f"rpc.{method}"]
        parts = dict(part.partition(":")[::2] for part in value.split(";"))
        if set(parts) != {"in", "out", "auth"}:
            raise GatewayDescriptorError(f"rpc.{method}: not in:...;out:...;auth:...")
        for direction in ("in", "out"):
            for item in parts[direction].split(","):
                index, _, type_name = item.partition("=")
                if not index.isdigit() or (type_name != "bytes" and type_name not in known_types):
                    raise GatewayDescriptorError(f"rpc.{method}: {item!r} is not index=type")


def build() -> bytes:
    """The bytes of the descriptor file."""
    files = compile_proto()
    pool = descriptor_pool.DescriptorPool()
    for file in files.file:
        pool.Add(file)
    source = next(f for f in files.file if f.name == PROTO)
    proto = pool.FindFileByName(PROTO)
    service = proto.services_by_name[SERVICE]

    head = df.read(HEAD)
    head_pairs = _head_pairs(head.formal)
    known = {m.full_name for f in files.file
             for m in _messages(pool.FindFileByName(f.name).message_types_by_name.values())}
    _check_rpcs(head_pairs, service, known)

    def file_id(match) -> str:
        try:
            return df.file_id(match.group(1))
        except OSError as e:
            raise GatewayDescriptorError(f"{HEAD}: {{file:{match.group(1)}}} is not read: {e}")

    head_pairs = {key: _FILE_REF.sub(file_id, value) for key, value in head_pairs.items()}
    class_id = df.folder_class_id(os.path.dirname(os.path.relpath(PATH, df.ROOT)))
    if class_id is None:
        raise GatewayDescriptorError(f"{PATH} is in a folder with no class")
    generated = {"service": service.full_name, "class": class_id}
    generated.update(schema_pairs(proto))
    generated.update(doc_pairs(source))
    for key in generated:
        if key in head_pairs:
            raise GatewayDescriptorError(f"{HEAD} gives {key}, which {PROTO} gives")
    pairs = {**head_pairs, **generated}
    for key, value in pairs.items():
        if "\n" in value or "=" in key:
            raise GatewayDescriptorError(f"{key}: a key with '=' or a value with a newline")
    formal = "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs))

    prose = head.prose
    general = general_prose(source)
    if general:
        prose += "\n\n" + general
    tags = ", ".join(head.tags)
    return f"tags: {tags}\n\n{prose}\n\n=== formal\n{formal}\n".encode("utf-8")


def main() -> None:
    data = build()
    with open(PATH, "wb") as f:
        f.write(data)
    d = df.read(PATH)
    print(f"{os.path.relpath(PATH)}: {len(d.formal)} bytes, id {df.formal_id(d.formal)}")


if __name__ == "__main__":
    main()
