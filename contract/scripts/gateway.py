"""Write the descriptors of the layers of the gRPC services of the node from their .proto.

The layers are in ``LAYERS``: ``celaut-gateway`` (the service ``Gateway`` of
``celaut.proto``, carried by bee-rpc), ``celaut-succession`` (the service ``Successions``
of ``extensions/succession.proto``, also carried by bee-rpc), ``celaut-chat`` and
``celaut-observe`` (the services of ``extensions/chat.proto`` and
``extensions/observe.proto``, with typed messages and no bee-rpc). The files are in ``contract/descriptors/protocols/address/``. This module is
only for the generation of those files: the node reads the files and does not use this
module. Run it from the root of the repository after each change to a .proto file or to
a head, also after a change to a comment only: ``python -m contract.scripts.gateway``.
``bash/generate_protos.sh`` runs it. ``tests/test_gateway_descriptor.py`` checks that the
file of celaut-gateway holds what this module writes.

Each descriptor has these sources:

- The head (``<tag>.head``), written by hand, in the format of a descriptor file: the
  tags, the start of the prose, and the lines of the formal that the .proto does not
  give (the meaning of each kind of authentication, the hash types of the id of a
  service, an example). The head holds no id: it names a descriptor file by its path, as
  ``{file:<path>}``, and this module writes the id of the file.
- The line ``rpc.<method>`` of each method. For celaut-gateway, ``protos.gateway_bee``
  gives it (``rpc_line``), and for celaut-succession ``protos.succession_bee``: the server
  and the client read the same table. For a service
  with typed messages, this module writes it from the method of the .proto and the kind
  of authentication in ``LAYERS``.
- The files of the contract: the line ``class`` (the class descriptor of the folder). The
  descriptor has no line ``refs`` from the script for the lexicons of the class descriptor
  (``technical-english-core`` and ``celaut-core``): the class descriptor names them
  (``classes/REASON.md``). The head gives the line ``refs`` with the lexicons of the
  domains that the class descriptor does not name (the codes of gRPC, TLS, and so on).
- The .proto, compiled with its comments (``--include_source_info``):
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
from typing import Dict, List, NamedTuple, Optional, Tuple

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
    """A .proto and its head do not agree."""


class LayerSpec(NamedTuple):
    """One layer that this module writes."""
    tag: str
    proto: str  # the path of the .proto, from contract/
    service: str  # the name of the service in the .proto
    # None: the rpc lines come from protos.gateway_bee. Else the kind of authentication of
    # each method of a service with typed messages.
    auth: Optional[Dict[str, str]] = None
    # For a service carried by bee-rpc: the module that holds its table of RPCs
    # (``<NAME>_RPCS`` and ``rpc_line``), as ``protos.gateway_bee`` does for the Gateway.
    bee_module: str = "protos.gateway_bee"
    bee_table: str = "GATEWAY_RPCS"

    @property
    def head(self) -> str:
        return os.path.join(HERE, self.tag + ".head")

    @property
    def path(self) -> str:
        return os.path.join(df.ROOT, "protocols", "address", self.tag + df.SUFFIX)


GATEWAY = LayerSpec("celaut-gateway", PROTO, SERVICE)
LAYERS = (
    GATEWAY,
    LayerSpec("celaut-succession", "extensions/succession.proto", "Successions",
              bee_module="protos.succession_bee", bee_table="SUCCESSION_RPCS"),
    # The server checks these kinds in src/gateway/extension_services.py and
    # src/manager/chat.py (Chat), and src/commands/observe.py (Observe).
    LayerSpec("celaut-chat", "extensions/chat.proto", "Chat",
              {"Send": "client_id", "GetThread": "client"}),
    LayerSpec("celaut-observe", "extensions/observe.proto", "Observe",
              {"Watch": "token"}),
)


def compile_proto(proto: str = PROTO) -> descriptor_pb2.FileDescriptorSet:
    """The .proto and its imports, with the comments of the source."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "proto.binpb")
        subprocess.run(
            [sys.executable, "-m", "grpc_tools.protoc", f"-I{CONTRACT}",
             "--include_imports", "--include_source_info",
             f"--descriptor_set_out={out}", os.path.join(CONTRACT, proto),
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


def doc_pairs(file: descriptor_pb2.FileDescriptorProto, service_name: str = SERVICE) -> Dict[str, str]:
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
        if service.name != service_name:
            continue
        if (_FILE_SERVICE, s) in comments:
            pairs["service.doc"] = comments[(_FILE_SERVICE, s)]
        for m, method in enumerate(service.method):
            path = (_FILE_SERVICE, s, _SERVICE_METHOD, m)
            if path in comments:
                pairs[f"rpc.{method.name}.doc"] = comments[path]
    return pairs


def _head_pairs(formal: bytes, head: str = HEAD) -> Dict[str, str]:
    pairs: Dict[str, str] = {}
    for line in formal.decode("utf-8").split("\n"):
        key, sep, value = line.partition("=")
        if not sep or key in pairs:
            raise GatewayDescriptorError(f"{head}: not one key=value line: {line!r}")
        pairs[key] = value
    return pairs


def _gateway_rpc_pairs(service, known_types: set, spec: Optional["LayerSpec"] = None
                       ) -> Dict[str, Tuple[str, str]]:
    """``rpc.<method>`` -> (the line, the kind of authentication), from the table of RPCs
    of ``spec`` (``GATEWAY_RPCS`` of ``protos.gateway_bee`` by default).

    Each RPC of the service is in the table, and each type of the table is known."""
    import importlib
    spec = spec or GATEWAY
    module = importlib.import_module(spec.bee_module)
    GATEWAY_RPCS = getattr(module, spec.bee_table)
    rpc_line = module.rpc_line
    served = {method.name for method in service.methods}
    if set(GATEWAY_RPCS) != served:
        raise GatewayDescriptorError(
            f"{spec.bee_module}.{spec.bee_table} and {spec.proto} do not give the same RPCs: "
            f"only in the table {sorted(set(GATEWAY_RPCS) - served)}, only in the proto "
            f"{sorted(served - set(GATEWAY_RPCS))}."
        )
    for method, rpc in sorted(GATEWAY_RPCS.items()):
        for table in (rpc.input, rpc.output):
            for index, message_type in table.items():
                name = "bytes" if message_type is bytes else message_type.DESCRIPTOR.full_name
                if (index == 0) != (name == "bytes") or (name != "bytes" and name not in known_types):
                    raise GatewayDescriptorError(f"rpc.{method}: index {index} is {name}")
    return {f"rpc.{m}": (rpc_line(m), rpc.auth) for m, rpc in GATEWAY_RPCS.items()}


def _count(streaming: bool) -> str:
    return "0 or more messages" if streaming else "1 message"


def _typed_rpc_pairs(spec: LayerSpec, service: descriptor_pb2.ServiceDescriptorProto
                     ) -> Dict[str, Tuple[str, str]]:
    """``rpc.<method>`` -> (the line, the kind of authentication), for a service with
    typed messages: the gRPC message is the protobuf message, with no bee-rpc."""
    served = {method.name for method in service.method}
    if set(spec.auth) != served:
        raise GatewayDescriptorError(
            f"{spec.tag}: LAYERS and {spec.proto} do not give the same RPCs: only in LAYERS "
            f"{sorted(set(spec.auth) - served)}, only in the proto {sorted(served - set(spec.auth))}."
        )
    return {
        f"rpc.{method.name}": (
            f"the client sends {_count(method.client_streaming)} "
            f"{method.input_type.lstrip('.')}; the server sends "
            f"{_count(method.server_streaming)} {method.output_type.lstrip('.')}; "
            f"the authentication is auth.{spec.auth[method.name]}",
            spec.auth[method.name],
        )
        for method in service.method
    }


def build(spec: LayerSpec = GATEWAY) -> bytes:
    """The bytes of the descriptor file of ``spec``."""
    files = compile_proto(spec.proto)
    pool = descriptor_pool.DescriptorPool()
    for file in files.file:
        pool.Add(file)
    source = next(f for f in files.file if f.name == spec.proto)
    proto = pool.FindFileByName(spec.proto)
    service = proto.services_by_name[spec.service]

    head = df.read(spec.head)
    head_pairs = _head_pairs(head.formal, spec.head)
    known = {m.full_name for f in files.file
             for m in _messages(pool.FindFileByName(f.name).message_types_by_name.values())}
    if spec.auth is None:
        rpcs = _gateway_rpc_pairs(service, known, spec)
    else:
        rpcs = _typed_rpc_pairs(spec, next(s for s in source.service if s.name == spec.service))
    used = {kind for _, kind in rpcs.values()}
    declared = {k[len("auth."):] for k in head_pairs if k.startswith("auth.")}
    if used != declared:
        raise GatewayDescriptorError(
            f"{spec.head}: the lines auth.<kind> must be the kinds that the RPCs use: "
            f"used {sorted(used)}, declared {sorted(declared)}."
        )

    def file_id(match) -> str:
        try:
            return df.file_id(match.group(1))
        except OSError as e:
            raise GatewayDescriptorError(f"{spec.head}: {{file:{match.group(1)}}} is not read: {e}")

    head_pairs = {key: _FILE_REF.sub(file_id, value) for key, value in head_pairs.items()}
    class_id = df.folder_class_id(os.path.dirname(os.path.relpath(spec.path, df.ROOT)))
    if class_id is None:
        raise GatewayDescriptorError(f"{spec.path} is in a folder with no class")
    generated = {"service": service.full_name, "class": class_id}
    generated.update({key: line for key, (line, _) in rpcs.items()})
    generated.update(schema_pairs(proto))
    generated.update(doc_pairs(source, spec.service))
    for key in generated:
        if key in head_pairs:
            raise GatewayDescriptorError(f"{spec.head} gives {key}, which {spec.proto} gives")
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
    for spec in LAYERS:
        data = build(spec)
        with open(spec.path, "wb") as f:
            f.write(data)
        d = df.read(spec.path)
        print(f"{os.path.relpath(spec.path)}: {len(d.formal)} bytes, id {df.formal_id(d.formal)}")


if __name__ == "__main__":
    main()
