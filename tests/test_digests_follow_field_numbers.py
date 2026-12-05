"""A statement is a Signed: every field of it moves the signed bytes.

The signed payload of a peer has the key and the time before the digest.
"""
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.identity import node_identity, statement_signature
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _statement():
    from src.database import ledger
    statement = celaut_pb2.BalanceStatement(
        ts=1798329600, relayed=True, account_ref=ledger.to_hash("aa" * 32),
        service_id=celaut_pb2.Hash(type=b"t", value=b"svc"),
        instance_ref=ledger.to_hash("bb" * 32), from_seq=3, to_seq=9, head_seq=12,
        head_hash=ledger.to_hash("cc" * 32), oldest_seq=2, retention_days=30,
    )
    statement.balance.n = "5000"
    return statement


def _add_movement(statement):
    from src.database import ledger
    statement.movements.append(
        ledger.movement_message("dd" * 32, 1, 5, 10, 10, "start", None, None))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class StatementSignedTests(unittest.TestCase):
    """A statement is signed as the bytes of its content in a ``Signed.Body``: every field
    moves the signed bytes, and a change after the signature does not verify."""

    def test_every_field_moves_the_signed_bytes(self):
        from cryptography.hazmat.primitives.asymmetric import ed25519
        from src.identity import signed as signed_mod
        key = ed25519.Ed25519PrivateKey.generate()
        peer_id = signed_mod.public_bytes(key).hex()
        signed = signed_mod.wrap_with(_statement(), key)
        self.assertTrue(statement_signature.verify(signed, peer_id))
        changes = {
            "ts": lambda s: setattr(s, "ts", s.ts + 1),
            "relayed": lambda s: setattr(s, "relayed", not s.relayed),
            "account_ref": lambda s: setattr(s.account_ref, "value", b"\xee" * 32),
            "service_id": lambda s: setattr(s.service_id, "value", b"other"),
            "instance_ref": lambda s: setattr(s.instance_ref, "value", b"\xff" * 32),
            "from_seq": lambda s: setattr(s, "from_seq", 4),
            "to_seq": lambda s: setattr(s, "to_seq", 10),
            "movements": _add_movement,
            "balance": lambda s: setattr(s.balance, "n", "5001"),
            "head_seq": lambda s: setattr(s, "head_seq", 13),
            "head_hash": lambda s: setattr(s.head_hash, "value", b"\xee" * 32),
            "oldest_seq": lambda s: setattr(s, "oldest_seq", 3),
            "retention_days": lambda s: setattr(s, "retention_days", 31),
            "receipts": lambda s: s.receipts.add(body=b"r", signature=b"s"),
        }
        fields = {f.name for f in celaut_pb2.BalanceStatement.DESCRIPTOR.fields}
        self.assertEqual(fields, set(changes))
        base = _statement().SerializeToString(deterministic=True)
        for name, change in changes.items():
            with self.subTest(field=name):
                statement = _statement()
                change(statement)
                self.assertNotEqual(statement.SerializeToString(deterministic=True), base)
                body = celaut_pb2.Signed.Body.FromString(signed.body)
                body.content = statement.SerializeToString()
                changed = celaut_pb2.Signed(body=body.SerializeToString(),
                                            signature=signed.signature)
                self.assertFalse(statement_signature.verify(changed, peer_id))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PeerDigestTests(unittest.TestCase):

    def test_the_payload_has_the_key_and_the_time_before_the_digest(self):
        self.assertEqual(node_identity.canonical_peer_payload("k", 5, "d"), "k|5|d")


if __name__ == "__main__":
    unittest.main()
