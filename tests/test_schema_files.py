"""The schema files (contract/descriptors/schemas/REASON.md) and the documents of the
extracts of the proto. The files hold what contract/scripts/schemas.py writes. Each
document that a schema names exists. No file is stale."""
import os
import subprocess
import sys
import tempfile
import unittest

from google.protobuf import descriptor_pb2

from src.utils import descriptor_file as df
from contract.scripts import schemas as script

ROOT = os.path.abspath(df.ROOT)


def _is_schema(rel: str) -> bool:
    return rel.startswith(script.SCHEMAS + "/") and rel.endswith(df.SUFFIX)


def _is_extract(rel: str) -> bool:
    return (rel.startswith(df.DOCUMENTS + "/") and rel.endswith(df.SUFFIX)
            and "-proto-" in os.path.basename(rel))


def _committed(keep) -> set:
    found = set()
    for base, _, names in os.walk(ROOT):
        for name in names:
            rel = os.path.relpath(os.path.join(base, name), ROOT)
            if keep(rel):
                found.add(rel)
    return found


class SchemaFilesTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.generated = script.files()

    def test_each_file_is_current(self):
        for rel, data in sorted(self.generated.items()):
            with self.subTest(file=rel):
                path = os.path.join(ROOT, rel)
                self.assertTrue(os.path.exists(path),
                                f"{rel} is missing: run python -m contract.scripts.schemas")
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), data,
                                     "run: python -m contract.scripts.schemas")

    def test_each_type_has_a_schema_file(self):
        for type_name in script.TYPES:
            with self.subTest(type=type_name):
                rel = script.schema_path(script.component_of(type_name))
                self.assertIn(rel, self.generated)
                self.assertTrue(os.path.exists(os.path.join(ROOT, rel)))

    def test_no_file_is_stale(self):
        expected = set(self.generated)
        self.assertEqual(_committed(_is_schema) - expected, set())
        self.assertEqual(_committed(_is_extract) - expected, set())

    def test_each_document_of_a_schema_exists(self):
        for rel in sorted(_committed(_is_schema)):
            with self.subTest(file=rel):
                formal = df.read(os.path.join(ROOT, rel)).formal
                ids = df.formal_value(formal, "documents").split(",")
                self.assertTrue(ids)
                for fid in ids:
                    self.assertIsNotNone(df.resolve(fid), f"no document for {fid}")

    def test_the_stone_in_each_schema_is_the_stone_of_the_repository(self):
        stone = df.file_id(script.STONE_DOCUMENT)
        for rel in sorted(_committed(_is_schema)):
            with self.subTest(file=rel):
                formal = df.read(os.path.join(ROOT, rel)).formal
                self.assertEqual(df.formal_value(formal, "base"), stone)

    def test_each_extract_ends_with_the_stone(self):
        stone = df.file_id(script.STONE_DOCUMENT)
        for rel in sorted(_committed(_is_extract)):
            with self.subTest(file=rel):
                formal = df.read(os.path.join(ROOT, rel)).formal
                self.assertTrue(formal.endswith(b"\nrefs=" + stone.encode()))


# ---- The tests below read the files and the compiled .proto with code of their own. ----

FD = descriptor_pb2.FieldDescriptorProto
SCALARS = {
    FD.TYPE_DOUBLE: "double", FD.TYPE_FLOAT: "float", FD.TYPE_INT64: "int64",
    FD.TYPE_UINT64: "uint64", FD.TYPE_INT32: "int32", FD.TYPE_FIXED64: "fixed64",
    FD.TYPE_FIXED32: "fixed32", FD.TYPE_BOOL: "bool", FD.TYPE_STRING: "string",
    FD.TYPE_BYTES: "bytes", FD.TYPE_UINT32: "uint32", FD.TYPE_SFIXED32: "sfixed32",
    FD.TYPE_SFIXED64: "sfixed64", FD.TYPE_SINT32: "sint32", FD.TYPE_SINT64: "sint64",
}


def _lines(rel: str) -> dict:
    """The lines ``key=value`` of the formal of a file."""
    out = {}
    for line in df.read(os.path.join(ROOT, rel)).formal.decode().split("\n"):
        key, _, value = line.partition("=")
        out[key] = value
    return out


def _schemas() -> dict:
    """``{path: {key: value}}`` for each schema file."""
    return {rel: _lines(rel) for rel in sorted(_committed(_is_schema))}


class _Proto:
    """The messages of the .proto files, read from a descriptor set of protoc."""

    def __init__(self):
        contract = os.path.join(ROOT, "..")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "set.binpb")
            subprocess.run(
                [sys.executable, "-m", "grpc_tools.protoc", f"-I{contract}",
                 "--include_imports", f"--descriptor_set_out={out}",
                 "--experimental_allow_proto3_optional"]
                + [os.path.join(contract, rel) for rel in script.SOURCES], check=True)
            files = descriptor_pb2.FileDescriptorSet()
            with open(out, "rb") as f:
                files.ParseFromString(f.read())
        self.messages = {}    # full name -> DescriptorProto (no map entry)
        self.entries = {}     # full name of a map entry -> DescriptorProto
        for file in files.file:
            if file.name in script.SOURCES:
                for m in file.message_type:
                    self._add(f".{file.package}" if file.package else "", m)

    def _add(self, prefix: str, message):
        full = f"{prefix}.{message.name}"
        if message.options.map_entry:
            self.entries[full] = message
        else:
            self.messages[full[1:]] = message
        for nested in message.nested_type:
            self._add(full, nested)

    def targets(self, name: str) -> set:
        """The messages that the fields of ``name`` name (the value of a map too)."""
        out = set()
        for field in self.messages[name].field:
            if field.type != FD.TYPE_MESSAGE:
                continue
            target = field.type_name
            if target in self.entries:
                value = [f for f in self.entries[target].field if f.name == "value"][0]
                if value.type != FD.TYPE_MESSAGE:
                    continue
                target = value.type_name
            out.add(target[1:])
        return out

    def reach(self, roots) -> set:
        seen, todo = set(), list(roots)
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(self.targets(name))
        return seen

    def fields(self, name: str) -> list:
        """The fields of ``name`` as ``number:cardinality:type``, the type of a message
        by its full name."""
        message = self.messages[name]
        out = []
        for f in sorted(message.field, key=lambda f: f.number):
            if f.type == FD.TYPE_MESSAGE and f.type_name in self.entries:
                kv = {x.name: x for x in self.entries[f.type_name].field}
                kind = lambda x: (x.type_name[1:] if x.type == FD.TYPE_MESSAGE
                                  else SCALARS[x.type])
                out.append(f"{f.number}:map:{kind(kv['key'])}:{kind(kv['value'])}")
                continue
            if f.label == FD.LABEL_REPEATED:
                card = "repeated"
            elif f.HasField("oneof_index") and not f.proto3_optional:
                card = "oneof." + message.oneof_decl[f.oneof_index].name
            elif f.proto3_optional or f.type == FD.TYPE_MESSAGE:
                card = "optional"
            else:
                card = "singular"
            kind = f.type_name[1:] if f.type == FD.TYPE_MESSAGE else SCALARS[f.type]
            out.append(f"{f.number}:{card}:{kind}")
        return out


class SchemaStructureTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.proto = _Proto()
        cls.schemas = _schemas()
        cls.ids = {df.file_id(rel): rel for rel in cls.schemas}
        cls.of_message = {}
        for rel, lines in cls.schemas.items():
            for name in lines["type"].split(","):
                cls.of_message.setdefault(name, []).append(rel)

    def _types_of(self, value: str):
        """The types in the value of a line ``fields.*``."""
        for field in value.split(","):
            number, card, rest = field.split(":", 2)
            if card == "map":
                key, _, rest = rest.partition(":")
                kinds = [key, rest]
            else:
                kinds = [rest]
            for kind in kinds:
                yield kind

    def _cites(self, lines: dict):
        """The ``(id, full name)`` that a schema cites, for each cited message."""
        for key, value in lines.items():
            if key.startswith("fields."):
                for kind in self._types_of(value):
                    if "/" in kind:
                        sid, _, name = kind.partition("/")
                        yield sid, name

    def test_each_cited_id_is_the_id_of_a_schema_that_holds_the_message(self):
        for rel, lines in self.schemas.items():
            for sid, name in self._cites(lines):
                with self.subTest(file=rel, cited=sid, name=name):
                    self.assertIn(sid, self.ids)
                    self.assertIn(name, self.schemas[self.ids[sid]]["type"].split(","))

    def test_the_graph_of_schemas_has_no_cycle_and_each_schema_reaches_the_stone(self):
        stone = df.file_id(script.STONE_DOCUMENT)
        edges = {rel: {self.ids[sid] for sid, _ in self._cites(lines)}
                 for rel, lines in self.schemas.items()}
        state = {}

        def visit(rel):
            self.assertNotEqual(state.get(rel), "open", f"cycle at {rel}")
            if state.get(rel) == "done":
                return
            state[rel] = "open"
            for other in sorted(edges[rel]):
                visit(other)
            state[rel] = "done"

        for rel in sorted(edges):
            visit(rel)
        for rel, lines in self.schemas.items():
            with self.subTest(file=rel):
                self.assertEqual(lines["base"], stone)
                document = os.path.join(ROOT, df.resolve(lines["documents"].split(",")[0]))
                self.assertTrue(df.read(document).formal.endswith(
                    b"\nrefs=" + stone.encode()))

    def test_each_reached_message_is_in_exactly_one_schema(self):
        reached = self.proto.reach(script.TYPES)
        for name in sorted(reached):
            with self.subTest(message=name):
                self.assertEqual(len(self.of_message.get(name, [])), 1)
        # A schema holds no message that the types do not reach.
        self.assertEqual(set(self.of_message), reached)
        for rel, lines in self.schemas.items():
            names = lines["type"].split(",")
            self.assertEqual(names, sorted(names))
            self.assertEqual(sorted(k[7:] for k in lines if k.startswith("fields.")),
                             names)

    def test_the_fields_in_the_formals_are_the_fields_of_the_proto(self):
        for rel, lines in self.schemas.items():
            names = set(lines["type"].split(","))
            for name in sorted(names):
                with self.subTest(message=name):
                    got = []
                    for field in lines[f"fields.{name}"].split(","):
                        number, card, rest = field.split(":", 2)
                        # An id has a ':' inside: split a map after its key only.
                        parts = list(rest.partition(":")[::2]) if card == "map" else [rest]
                        plain = []
                        for part in parts:
                            if "/" in part:
                                sid, _, full = part.partition("/")
                                self.assertIn(sid, self.ids)
                                self.assertNotIn(full, names)
                                part = full
                            elif part in self.of_message:
                                self.assertIn(part, names)
                            plain.append(part)
                        got.append(f"{number}:{card}:" + ":".join(plain))
                    self.assertEqual(got, self.proto.fields(name))

    def test_the_messages_of_a_loop_are_in_one_schema(self):
        reach = {name: self.proto.reach(self.proto.targets(name))
                 for name in self.proto.reach(script.TYPES)}
        loops = 0
        for a in reach:
            for b in reach[a]:
                if a in reach[b]:
                    loops += 1
                    with self.subTest(a=a, b=b):
                        self.assertEqual(self.of_message[a], self.of_message[b])
        self.assertGreater(loops, 0)
        # The loops that the plan names.
        for loop in (("celaut.Service", "celaut.Service.Workload",
                      "celaut.Service.Workload.Dependency", "celaut.Service.Group",
                      "celaut.Service.Clause"),
                     ("celaut.Layer",)):
            with self.subTest(loop=loop):
                self.assertEqual(len({tuple(self.of_message[m]) for m in loop}), 1)
        # A message in no loop has a schema of its own.
        for name, rels in self.of_message.items():
            if name not in reach[name]:
                self.assertEqual(self.schemas[rels[0]]["type"], name)


LEXICONS = "lexicons"
META = ("class", "name", "refs")


class LexiconTests(unittest.TestCase):

    @staticmethod
    def _keys(name: str) -> set:
        rel = f"{LEXICONS}/{name}{df.SUFFIX}"
        return {k for k in _lines(rel) if k and k not in META}

    def test_protobuf_encoding_holds_uint32_and_uint64_and_rpc_serialization_does_not(self):
        self.assertTrue({"uint32", "uint64"} <= self._keys("protobuf-encoding"))
        self.assertFalse({"uint32", "uint64"} & self._keys("rpc-serialization"))

    def test_no_key_is_in_two_lexicons(self):
        seen = {}
        for name in sorted(os.listdir(os.path.join(ROOT, LEXICONS))):
            if not name.endswith(df.SUFFIX):
                continue
            for key in self._keys(name[:-len(df.SUFFIX)]):
                with self.subTest(key=key):
                    self.assertNotIn(key, seen, f"{key} is in {seen.get(key)} and {name}")
                seen[key] = name


if __name__ == "__main__":
    unittest.main()
