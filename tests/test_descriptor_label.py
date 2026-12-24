"""``descriptor_file.label``: the name that a person sees (#802, preparation).

The name comes from the parts: the first tag of the file of the contract that has the
same local hash, or ``unknown`` and the start of the hash. A guard test keeps all the code
on ``formal_parts.parts_of``.
"""
import ast
import os
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut
from src.identity.transport_stack import compare_layer_stacks, transport_tags
from src.utils import descriptor_file, keyvalue, policies
from src.utils.service_envs import env_specs
from src.utils.service_report import build_report

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
TCP = "protocols/address/tcp.descriptor"


def _custom(text: bytes = b"my.key=1") -> celaut.Descriptor:
    message = celaut.Descriptor()
    message.parts.add().text = text
    return message


def _unknown_name(descriptor, bibliography=None) -> str:
    return f"unknown {descriptor_file.local_hash(descriptor, bibliography)[:12]}"


class TestLabel(unittest.TestCase):

    def test_a_known_descriptor_has_the_first_tag_of_its_file(self):
        self.assertEqual(descriptor_file.label(descriptor_file.load_message(TCP)), "tcp")
        arch = descriptor_file.load_message("architectures/linux-amd64.descriptor")
        self.assertEqual(descriptor_file.label(arch), "linux-amd64")

    def test_an_unknown_descriptor_has_its_hash(self):
        custom = _custom()
        self.assertEqual(descriptor_file.label(custom), _unknown_name(custom))

    def test_the_bibliography_of_a_message_gives_the_same_name(self):
        rel = "protocols/address/celaut-gateway.descriptor"
        service = celaut.Service()
        service.container.node_protocol.add(protocol=descriptor_file.load_message(rel))
        bibliography = descriptor_file.message_bibliography([service])
        self.assertTrue(bibliography, "the file must name other files")
        message = service.container.node_protocol[0].protocol
        self.assertEqual(descriptor_file.label(message, bibliography), "celaut-gateway")

    def test_each_file_of_the_contract_has_its_first_tag(self):
        view = descriptor_file.catalog_view()
        by_hash = {}
        for i in range(len(view)):
            by_hash.setdefault(descriptor_file.local_hash(view[i]), descriptor_file.file_tags(view.rels[i])[0])
        for i in range(len(view)):
            self.assertEqual(descriptor_file.label(view[i]),
                             by_hash[descriptor_file.local_hash(view[i])], view.rels[i])

    def test_a_descriptor_with_no_parts_has_no_name(self):
        self.assertEqual(descriptor_file.label(celaut.Descriptor()), "")

    def test_a_reference_with_no_entry_is_unknown(self):
        broken = celaut.Descriptor()
        broken.parts.add().ref = 7
        self.assertEqual(descriptor_file.label(broken, []), "unknown")
        broken.parts[0].ref = 10 ** 6
        self.assertEqual(descriptor_file.label(broken), "unknown")

    def test_a_localized_unknown_descriptor_keeps_its_hash(self):
        original = _custom()
        expected = _unknown_name(original)
        descriptor_file.localize(original, [], {})
        self.assertEqual(descriptor_file.label(original), expected)


class TestWhatAPersonSees(unittest.TestCase):

    def test_the_format_of_a_variable(self):
        service = celaut.Service()
        keyvalue.from_dict(service.container.environment_variables,
                           {"KEY": descriptor_file.load_message("environment_formats/any.descriptor")})
        self.assertEqual(env_specs(service)[0].tags, ("any",))

    def test_the_report(self):
        service = celaut.Service()
        service.container.architecture.CopyFrom(descriptor_file.load_message("architectures/linux-amd64.descriptor"))
        service.container.node_protocol.add(protocol=descriptor_file.load_message(TCP))
        report = build_report("id", service)
        sections = {s["key"]: "\n".join(s["lines"]) for s in report["sections"]}
        self.assertEqual(report["architecture"], ["linux-amd64"])
        self.assertIn("Architecture: linux-amd64", sections["machine"])
        self.assertIn("- tcp", sections["machine"])

    def test_the_layers_of_a_comparison(self):
        theirs = [descriptor_file.load_message(TCP)]
        ours = [descriptor_file.load_message(TCP)]
        self.assertEqual(compare_layer_stacks(ours, theirs, None, None),
                         [{"tags": ["tcp"], "their_tags": ["tcp"], "status": "match"}])
        self.assertEqual(transport_tags([celaut.Layer(protocol=descriptor_file.load_message(TCP))], None), ["tcp"])

    def test_the_name_of_a_policy_in_an_error(self):
        policy = celaut.Policy(descriptor=_custom())
        self.assertEqual(policies.describe(policy), f"policy '{_unknown_name(policy.descriptor)}'")


# The reads of ``.parts`` that are not the parts of a message, and ``parts_of`` itself.
NOT_PARTS = {
    "utils/formal_parts.py": {"descriptor.parts"},
    "utils/stored_form.py": {"self.parts"},
}


class TestOneReaderOfTheParts(unittest.TestCase):

    def test_no_code_reads_the_parts_of_a_message_directly(self):
        found = []
        for folder, _, names in os.walk(SRC):
            for name in names:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, SRC)
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read())
                for node in ast.walk(tree):
                    if isinstance(node, ast.Attribute) and node.attr == "parts" \
                            and ast.unparse(node) not in NOT_PARTS.get(rel, ()):
                        found.append(f"{rel}:{node.lineno}: {ast.unparse(node)}")
        self.assertEqual(found, [], "use formal_parts.parts_of")


if __name__ == "__main__":
    unittest.main()
