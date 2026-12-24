"""The descriptor of the layer celaut-gateway holds what contract/scripts/gateway.py writes.

The script writes the file from celaut.proto and contract/scripts/celaut-gateway.head.
These tests check that the file is current, that the formal holds the schema and the
comment of each element, and that the prose holds the comments that belong to no message.
"""
import re
import unittest

from src.utils import descriptor_file as df

IMPORT_ERROR = None
try:
    import grpc_tools  # noqa: F401
    from contract.scripts import gateway
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing dependencies: {IMPORT_ERROR}")
class GatewayDescriptorTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.data = gateway.build()
        cls.d = df.parse(cls.data)
        cls.pairs = dict(line.split("=", 1) for line in cls.d.formal.decode().split("\n"))

    def test_the_file_is_current(self):
        with open(gateway.PATH, "rb") as f:
            self.assertEqual(f.read(), self.data, "run: python -m contract.scripts.gateway")

    def test_each_rpc_has_its_indices_and_its_comment(self):
        rpcs = [k for k in self.pairs if k.startswith("rpc.") and not k.endswith(".doc")]
        self.assertTrue(rpcs)
        for key in rpcs:
            with self.subTest(key):
                self.assertRegex(
                    self.pairs[key],
                    r"^the client sends objects with these types: [^;]*; "
                    r"the server sends objects with these types: [^;]*; "
                    r"the authentication is auth\.[a-z+-]+$")
                kind = self.pairs[key].rsplit("auth.", 1)[1]
                self.assertTrue(self.pairs.get(f"auth.{kind}"), kind)
                self.assertTrue(self.pairs.get(f"{key}.doc"))

    def test_each_message_has_its_schema_and_its_comment(self):
        messages = [k for k in self.pairs
                    if k.startswith("schema.") and not k.endswith(".doc")]
        self.assertTrue(messages)
        for key in messages:
            with self.subTest(key):
                self.assertTrue(self.pairs.get(f"{key}.doc"), f"{key} has no comment")

    def test_each_field_has_its_comment(self):
        for key, value in self.pairs.items():
            if not key.startswith("schema.") or key.endswith(".doc"):
                continue
            for item in filter(None, value.split(",")):
                number = item.split(":", 1)[0]
                with self.subTest(message=key, field=number):
                    self.assertTrue(self.pairs.get(f"{key}.{number}.doc"))

    def test_the_prose_has_the_comments_that_belong_to_no_message(self):
        self.assertIn("NAMES.", self.d.prose)
        # The life of an instance is the comment of InstanceState, so it is in its doc.
        self.assertNotIn("The life of an instance", self.d.prose)
        self.assertIn("A hibernated instance keeps its identity",
                      self.pairs["schema.celaut.InstanceState.doc"])
        self.assertNotIn("-----", self.d.prose)

    def test_a_comment_names_only_a_block_that_the_prose_has(self):
        # "(see Device)" names a message. "(see Names)" names a block of the prose.
        messages = {k[len("schema."):].rsplit(".", 1)[-1] for k in self.pairs
                    if k.startswith("schema.") and not k.endswith(".doc")}
        for key, value in self.pairs.items():
            if not key.endswith(".doc"):
                continue
            for block in re.findall(r"\(see ([A-Z][A-Za-z ]*)\)", value):
                if block in messages:
                    continue
                with self.subTest(key=key, block=block):
                    self.assertIn(f"\n{block.upper()}. ", f"\n{self.d.prose}")


if __name__ == "__main__":
    unittest.main()
