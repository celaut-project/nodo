"""Two formals of the layer celaut-gateway conflict only where the rules say so.

A schema.* or rpc.* key that one side only has is not a conflict. A schema.<message> key
that both sides have must agree on each field number that both declare. A .doc key that
both sides have must be equal: the comment is the meaning of the element.
"""
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.identity.transport_stack import formal_conflicts
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class FormalConflictTests(unittest.TestCase):

    def test_a_field_that_one_side_only_has_is_not_a_conflict(self):
        self.assertEqual(formal_conflicts(
            b"schema.celaut.A=1:singular:string",
            b"schema.celaut.A=1:singular:string,2:singular:bool",
        ), {})

    def test_a_field_number_is_ascii_digits(self):
        """``str.isdigit`` took ``"\u0662"`` and ``"02"`` as field numbers that are not 2,
        so a field 2 of another type was a field that one side only has."""
        ours = b"schema.celaut.A=1:singular:string,2:singular:int64"
        for number in ("\u0662", "02", "+2", "\uff12"):
            with self.subTest(number=number):
                theirs = f"schema.celaut.A=1:singular:string,{number}:singular:bool".encode()
                self.assertIn("schema.celaut.A", formal_conflicts(ours, theirs))
        self.assertEqual(formal_conflicts(ours, ours), {})

    def test_a_comment_that_one_side_only_has_is_not_a_conflict(self):
        self.assertEqual(formal_conflicts(
            b"schema.celaut.A=1:singular:string\nschema.celaut.A.1.doc=The name.",
            b"schema.celaut.A=1:singular:string",
        ), {})

    def test_two_comments_of_one_field_must_be_equal(self):
        self.assertIn("schema.celaut.A.1.doc", formal_conflicts(
            b"schema.celaut.A=1:singular:string\nschema.celaut.A.1.doc=The name.",
            b"schema.celaut.A=1:singular:string\nschema.celaut.A.1.doc=The label.",
        ))

    def test_two_comments_of_one_rpc_must_be_equal(self):
        self.assertIn("rpc.Ping.doc", formal_conflicts(
            b"rpc.Ping.doc=Returns an Ack.",
            b"rpc.Ping.doc=Returns nothing.",
        ))


if __name__ == "__main__":
    unittest.main()
