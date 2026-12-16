"""The definition in a schema: the text of the type and of the types that it reaches
(``schemas/REASON.md``, line ``documents``)."""
import re
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from src.identity import schemas  # noqa: E402
from src.utils import descriptor_file  # noqa: E402


def _top_level(descriptor):
    while descriptor.containing_type:
        descriptor = descriptor.containing_type
    return descriptor.name


def _reached(root):
    """The top-level types that ``root`` reaches, by the generated descriptors."""
    found, todo = set(), [root]
    while todo:
        d = todo.pop()
        top = d
        while top.containing_type:
            top = top.containing_type
        if top.name in found:
            continue
        found.add(top.name)
        stack = [top]
        while stack:
            x = stack.pop()
            todo.extend(f.message_type for f in x.fields if f.message_type)
            stack.extend(x.nested_types)
    return found


def _catalog(type_name):
    """The bibliography of ``schemas.schema(type_name)``: the files and the documents."""
    return descriptor_file.catalog_view(extras=schemas.documents(type_name))


def _text(type_name):
    parts = schemas._extracts(type_name)
    assert len(parts) == 1, parts
    return parts[0][1].decode("utf-8")


class SchemaDefinitionTests(unittest.TestCase):
    def test_the_formal_has_only_the_keys_that_define_the_schema(self):
        formal = descriptor_file.formal_text(schemas.schema("celaut.Peer"), _catalog("celaut.Peer")).decode()
        self.assertEqual([line.split("=", 1)[0] for line in formal.split("\n")],
                         ["base", "class", "documents", "language", "refs", "type"])

    def test_the_text_has_the_types_that_the_root_reaches_and_no_other(self):
        for root in (celaut.Service, celaut.Peer, celaut.Signed):
            with self.subTest(root.DESCRIPTOR.name):
                names = re.findall(r"^(?:message|enum|service) (\w+)", _text(root.DESCRIPTOR.full_name), re.M)
                self.assertEqual(set(names), _reached(root.DESCRIPTOR))

    def test_service_does_not_reach_the_layer_above_the_serialization(self):
        for _rel, text in schemas._extracts("celaut.Service"):
            self.assertNotIn("package buffer", text.decode())
            self.assertNotIn("import ", text.decode())

    def test_the_text_keeps_the_comments_and_the_order_of_the_file(self):
        text = _text("celaut.Service")
        self.assertTrue(text.startswith('syntax = "proto3";\npackage celaut;\n\n// '))
        self.assertIn("// The schema of this message: a requirement.", text)
        source = open(schemas.CONTRACT_DIR + "/celaut.proto", encoding="utf-8").read()
        self.assertEqual(text.index("message Descriptor {") < text.index("message Service {"),
                         source.index("message Descriptor {") < source.index("message Service {"))

    def test_the_formal_names_the_id_of_the_text(self):
        for name in ("celaut.Service", "celaut.Peer"):
            with self.subTest(name):
                documents = schemas.documents(name)
                parts = list(schemas.schema(name).formal)
                # The formal names each document by a reference, and a document is its text
                # and a reference to the stone.
                refs = [p.ref for p in parts if p.WhichOneof("part") == "ref"]
                first_extra = len(descriptor_file.catalog_view())
                self.assertEqual(
                    sorted(r for r in refs if r >= first_extra),
                    list(range(first_extra, first_extra + len(documents))))
                for document in documents:
                    self.assertEqual([p.WhichOneof("part") for p in document.formal], ["text", "ref"])
                texts = [bytes(d.formal[0].text) for d in documents]
                self.assertEqual(texts, [text for _rel, text in schemas._extracts(name)])

    def test_two_types_have_two_schemas(self):
        self.assertNotEqual(list(schemas.schema("celaut.Service").formal), list(schemas.schema("celaut.Peer").formal))
        self.assertTrue(schemas.is_schema_of(schemas.schema("celaut.Peer"), "celaut.Peer", None))
        self.assertFalse(schemas.is_schema_of(schemas.schema("celaut.Peer"), "celaut.Service", None))

    def test_a_reference_with_no_bibliography_is_not_a_schema(self):
        self.assertFalse(schemas.is_schema_of(schemas.schema("celaut.Peer"), "celaut.Peer"))
        self.assertFalse(schemas.is_schema_of(celaut.Descriptor(), "celaut.Peer", None))

    def test_the_schema_is_equal_behind_the_bibliography_of_a_body(self):
        body = celaut.Signed.Body(context=schemas.schema("celaut.Peer"))
        entries = descriptor_file.message_bibliography(
            [body], extras=schemas.documents("celaut.Peer"))
        self.assertTrue(schemas.is_schema_of(body.context, "celaut.Peer", entries))
        self.assertFalse(schemas.is_schema_of(body.context, "celaut.Service", entries))
        # One byte more in the text of a document makes another schema.
        changed = [celaut.Descriptor.FromString(e.SerializeToString()) for e in entries]
        for entry in changed:
            if len(entry.formal) == 2 and entry.formal[0].WhichOneof("part") == "text":
                entry.formal[0].text = entry.formal[0].text + b" "
        self.assertFalse(schemas.is_schema_of(body.context, "celaut.Peer", changed))


if __name__ == "__main__":
    unittest.main()
