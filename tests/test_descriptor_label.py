"""``descriptor_file.label``: the name that a person sees (#802, preparation).

The name comes from the formal: the first tag of the file of the contract that has the
same local hash, or ``unknown`` and the start of the hash. The tags of a message do not
give the name. A guard test keeps all the code on ``formal_parts.parts_of``.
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


def _lying(rel: str) -> celaut.Descriptor:
    """The file ``rel`` with a tag that says another thing."""
    message = descriptor_file.load_message(rel)
    del message.tags[:]
    message.tags.append("liar")
    return message


def _custom(*tags, text: bytes = b"my.key=1") -> celaut.Descriptor:
    message = celaut.Descriptor(tags=list(tags))
    message.formal.add().text = text
    return message


def _unknown_name(descriptor, bibliography=None) -> str:
    return f"unknown {descriptor_file.local_hash(descriptor, bibliography)[:12]}"


class TestLabel(unittest.TestCase):

    def test_a_known_descriptor_has_the_first_tag_of_its_file(self):
        self.assertEqual(descriptor_file.label(_lying(TCP)), "tcp")
        arch = _lying("architectures/linux-amd64.descriptor")
        self.assertEqual(descriptor_file.label(arch), "linux-amd64")

    def test_an_unknown_descriptor_has_its_hash(self):
        custom = _custom("tcp")
        self.assertEqual(descriptor_file.label(custom), _unknown_name(custom))

    def test_the_bibliography_of_a_message_gives_the_same_name(self):
        rel = "protocols/address/celaut-gateway.descriptor"
        service = celaut.Service()
        service.container.node_protocol.add(protocol=_lying(rel))
        bibliography = descriptor_file.message_bibliography([service])
        self.assertTrue(bibliography, "the file must name other files")
        message = service.container.node_protocol[0].protocol
        self.assertEqual(descriptor_file.label(message, bibliography), "celaut-gateway")

    def test_each_file_of_the_contract_has_its_first_tag(self):
        view = descriptor_file.catalog_view()
        by_hash = {}
        for i in range(len(view)):
            by_hash.setdefault(descriptor_file.local_hash(view[i]), view[i].tags[0])
        for i in range(len(view)):
            self.assertEqual(descriptor_file.label(view[i]),
                             by_hash[descriptor_file.local_hash(view[i])], view.rels[i])

    def test_a_descriptor_with_no_parts_has_its_tag_or_nothing(self):
        self.assertEqual(descriptor_file.label(celaut.Descriptor(tags=["simulated"])), "simulated")
        self.assertEqual(descriptor_file.label(celaut.Descriptor()), "")

    def test_a_reference_with_no_entry_is_unknown(self):
        broken = celaut.Descriptor(tags=["tcp"])
        broken.formal.add().ref = 7
        self.assertEqual(descriptor_file.label(broken, []), "unknown")
        broken.formal[0].ref = 10 ** 6
        self.assertEqual(descriptor_file.label(broken), "unknown")

    def test_a_localized_unknown_descriptor_keeps_its_hash(self):
        original = _custom("x")
        expected = _unknown_name(original)
        descriptor_file.localize(original, [], {})
        self.assertEqual(descriptor_file.label(original), expected)


class TestWhatAPersonSees(unittest.TestCase):

    def test_the_format_of_a_variable(self):
        service = celaut.Service()
        keyvalue.from_dict(service.container.environment_variables,
                           {"KEY": _lying("environment_formats/any.descriptor")})
        self.assertEqual(env_specs(service)[0].tags, ("any",))

    def test_the_ledger_of_a_reputation_proof(self):
        from types import SimpleNamespace
        from src.commands import inspect_service
        proof = celaut.Contract(ledger=_lying("ledgers/ergo-mainnet.descriptor"))
        # registry.Metadata has no reputation_proofs field: a stand-in gives the proof.
        metadata = SimpleNamespace(reputation_proofs=[proof])
        expected = descriptor_file.load_message("ledgers/ergo-mainnet.descriptor").tags[0]
        self.assertEqual(inspect_service._proofs(metadata)[0]["ledger"], expected)

    def test_the_report(self):
        service = celaut.Service()
        service.container.architecture.CopyFrom(_lying("architectures/linux-amd64.descriptor"))
        service.container.node_protocol.add(protocol=_lying(TCP))
        report = build_report("id", service)
        sections = {s["key"]: "\n".join(s["lines"]) for s in report["sections"]}
        self.assertEqual(report["architecture"], ["linux-amd64"])
        self.assertIn("Architecture: linux-amd64", sections["machine"])
        self.assertIn("- tcp", sections["machine"])
        self.assertNotIn("liar", sections["machine"])

    def test_the_layers_of_a_comparison(self):
        theirs = [_lying(TCP)]
        ours = [descriptor_file.load_message(TCP)]
        self.assertEqual(compare_layer_stacks(ours, theirs, None, None),
                         [{"tags": ["tcp"], "their_tags": ["tcp"], "status": "match"}])
        self.assertEqual(transport_tags([celaut.Layer(protocol=_lying(TCP))], None), ["tcp"])

    def test_the_name_of_a_policy_in_an_error(self):
        policy = celaut.Policy(descriptor=_custom("share"))
        self.assertEqual(policies.describe(policy), f"policy '{_unknown_name(policy.descriptor)}'")


# The reads of ``.formal`` that are not the parts of a message: the bytes of a descriptor
# file, a setting, or an address of an invitation.
NOT_PARTS = {
    "commands/offer.py": {"d.formal"},
    "gateway/client_pow.py": {"_POW.formal"},
    "identity/schemas.py": {
        "descriptor_file.read(os.path.join(descriptor_file.ROOT, STONE_DOCUMENT)).formal",
        "descriptor_file.read(os.path.join(descriptor_file.ROOT, rel)).formal",
        "descriptor_file.read(path).formal",
        "_read(path).formal",
    },
    "reputation_system/contracts/ergo/opinion_types.py": {"descriptor_file.read(path).formal"},
    "reputation_system/envs.py": {"descriptor_file.read(PROTOCOL_DESCRIPTOR).formal"},
    "utils/descriptor_file.py": {
        "d.formal",
        "catalog.load(i)[0].formal",
        "read(os.path.join(root, CLASSES, name + SUFFIX)).formal",
        "read(os.path.join(root, rel)).formal",
        "parse(done.stdout).formal",
    },
    "utils/formal_parts.py": {"descriptor.formal"},
    "utils/on_close.py": {"descriptor_file.read(os.path.join(descriptor_file.ROOT, REL)).formal"},
    "utils/peer_invite.py": {"addr.formal"},
    "utils/policies.py": {"_setting_file(SHARE).formal", "_setting_file(READ_MODE).formal",
                          "_setting_file(ENTRY_METADATA).formal", "_setting_file(ACCESS).formal",
                          "_setting_file(TUNNEL_AUTH).formal", "_setting_file(WAKE).formal",
                          "_setting_file(RECEIPTS).formal", "_setting_file(REMAINING_HOPS).formal",
                          "_setting_file(NOTICE).formal", "_setting_file(CONFIG_FILE).formal",
                          "s.formal"},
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
                    if isinstance(node, ast.Attribute) and node.attr == "formal" \
                            and ast.unparse(node) not in NOT_PARTS.get(rel, ()):
                        found.append(f"{rel}:{node.lineno}: {ast.unparse(node)}")
        self.assertEqual(found, [], "use formal_parts.parts_of")


if __name__ == "__main__":
    unittest.main()
