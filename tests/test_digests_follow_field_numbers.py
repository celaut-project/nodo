"""The digest of a Peer, a reputation proof and an offer follows the numbers of the fields.
A statement is a ``Signed``: every field of it moves the signed bytes.

Each text is written here by hand, part by part, in the order of the numbers of the fields
of ``celaut.proto``. Another implementation can reproduce a digest from the message and
this list only. A test also fails when a field of the message does not move the digest.
"""
import hashlib
import struct
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.utils import uri_facts
    from protos import celaut_pb2
    from src.identity import execution_receipt, node_identity, statement_signature
    from src.reputation_system import offchain_proof
    from src.utils.cost_functions import signed_offer
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _hex(text):
    return text.encode("utf-8").hex()


def _blake(text):
    return hashlib.blake2b(text.encode("utf-8"), digest_size=32).hexdigest()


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


def _offer():
    offer = celaut_pb2.EstimatedCost(
        maintenance_seconds_loop=60, price_bounded=True, price_volatility=0.5,
        volatility_period_seconds=3600, valid_until=1798333200, closes_at=1798340000,
        on_close=celaut_pb2.ON_CLOSE_STOP, signature="ignored",
    )
    offer.cost.n = "100"
    offer.init_maintenance_cost.n = "7"
    offer.max_maintenance_cost.n = "9"
    entry = offer.launch_scarcity.add()
    entry.key = "ram"
    entry.value = 250000
    return offer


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
class OfferDigestTests(unittest.TestCase):

    def test_the_text_is_in_the_order_of_the_numbers_of_the_fields(self):
        expected = "|".join((
            _hex("100"), _hex("7"), _hex("9"),      # cost 1, init 2, max 3
            "60",                                   # maintenance_seconds_loop = 4
            "ram=250000",                           # launch_scarcity = 5
            "1",                                    # price_bounded = 6
            struct.pack(">f", 0.5).hex(),           # price_volatility = 7
            "3600",                                 # volatility_period_seconds = 8
            "1798333200", "1798340000",             # valid_until = 9, closes_at = 10
            str(int(celaut_pb2.ON_CLOSE_STOP)),     # on_close = 11
        ))
        self.assertEqual(signed_offer.offer_digest(_offer()), _blake(expected))

    def test_the_load_is_sorted_by_key_and_joined_by_a_semicolon(self):
        offer = _offer()
        extra = offer.launch_scarcity.add()
        extra.key = "cpu"
        extra.value = 1
        expected = "|".join((
            _hex("100"), _hex("7"), _hex("9"), "60", "cpu=1;ram=250000", "1",
            struct.pack(">f", 0.5).hex(), "3600", "1798333200", "1798340000",
            str(int(celaut_pb2.ON_CLOSE_STOP)),
        ))
        self.assertEqual(signed_offer.offer_digest(offer), _blake(expected))

    def test_every_field_but_the_signature_moves_the_digest(self):
        base = signed_offer.offer_digest(_offer())
        changes = {
            "cost": lambda o: setattr(o.cost, "n", "101"),
            "init_maintenance_cost": lambda o: setattr(o.init_maintenance_cost, "n", "8"),
            "max_maintenance_cost": lambda o: setattr(o.max_maintenance_cost, "n", "10"),
            "maintenance_seconds_loop": lambda o: setattr(o, "maintenance_seconds_loop", 61),
            "launch_scarcity": lambda o: setattr(o.launch_scarcity[0], "value", 1),
            "price_bounded": lambda o: setattr(o, "price_bounded", False),
            "price_volatility": lambda o: setattr(o, "price_volatility", 0.25),
            "volatility_period_seconds": lambda o: setattr(o, "volatility_period_seconds", 1),
            "valid_until": lambda o: setattr(o, "valid_until", o.valid_until + 1),
            "closes_at": lambda o: setattr(o, "closes_at", o.closes_at + 1),
            "on_close": lambda o: setattr(o, "on_close", celaut_pb2.ON_CLOSE_STOP + 1),
        }
        fields = {f.name for f in celaut_pb2.EstimatedCost.DESCRIPTOR.fields}
        self.assertEqual(fields - {"signature"}, set(changes))
        for name, change in changes.items():
            with self.subTest(field=name):
                offer = _offer()
                change(offer)
                self.assertNotEqual(signed_offer.offer_digest(offer), base)


def _peer():
    peer = celaut_pb2.Peer(public_key="ab" * 32, ts=1798329600, signature="ignored")
    peer.signature_scheme.components.add(tags=["ed25519"], prose="Ed25519", formal=b"\x03")
    uri = peer.uri.add(ip="1.2.3.4", port=8080, facts=[uri_facts.expiry_fact(1800000000)])
    uri.protocol[0].protocol.tags.append("tcp")
    uri.protocol_stack.add(tags=["tls"], prose="TLS", formal=b"\x01")
    from src.utils import keyvalue
    keyvalue.set_value(peer.rates, "build_mu", celaut_pb2.Amount(n="10"))
    keyvalue.set_value(peer.rates, "net_mu_per_gib", celaut_pb2.Amount(n="20"))
    keyvalue.set_value(peer.limits, "max_concurrent_connections:*", 5)
    peer.activity_window.on_close = celaut_pb2.ON_CLOSE_STOP
    peer.activity_window.spans.add(start_minute=1320, end_minute=360)
    return peer


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PeerDigestTests(unittest.TestCase):

    def test_the_text_is_in_the_order_of_the_numbers_of_the_fields(self):
        expected = "|".join((
            "03~ed25519~Ed25519",                                 # signature_scheme = 2
            "1.2.3.4~8080~1800000000"                             # uri = 5: ip, port, expiry,
            "~~tcp~"                                              # the transport (formal, tags, prose)
            "~01~tls~TLS",                                        # and the stack
            "",                                                   # payment_contracts = 6
            "build_mu=10;net_mu_per_gib=20",                      # rates = 7
            "max_concurrent_connections:*=5",                     # limits = 8
            "",                                                   # resources = 9
            "",                                                   # devices = 10
            f"w:{int(celaut_pb2.ON_CLOSE_STOP)}:1320-360",        # activity_window = 11
        ))
        digest = hashlib.blake2b(expected.encode("utf-8"), digest_size=32).hexdigest()
        self.assertEqual(node_identity.canonical_peer_content_digest(_peer()), digest)

    def test_the_payload_has_the_key_and_the_time_before_the_digest(self):
        self.assertEqual(node_identity.canonical_peer_payload("k", 5, "d"), "k|5|d")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReputationProofDigestTests(unittest.TestCase):

    def _proof(self):
        proof = celaut_pb2.ReputationProof(
            publisher="ab" * 32, ts=1798329600, pow_nonce=77, signature="ignored")
        proof.signature_scheme.components.add(tags=["ed25519"], formal=b"\x03")
        proof.opinions.add(type="celaut-node", object="cd" * 32, amount=40, positive=True,
                           content=b"hi")
        proof.ledger_proofs.add().ledger.tags.append("ergo")
        return proof

    def test_the_text_is_in_the_order_of_the_numbers_of_the_fields(self):
        proof = self._proof()
        opinion = "~".join((_hex("celaut-node"), _hex("cd" * 32), "40", "1", b"hi".hex(), ""))
        pointer = node_identity.canonical_contract_message(proof.ledger_proofs[0])
        base = _blake("|".join((
            "ab" * 32,                                            # publisher = 1
            execution_receipt.canonical_scheme(proof.signature_scheme),   # signature_scheme = 2
            "1798329600",                                         # ts = 3
            opinion,                                              # opinions = 6
            pointer,                                              # ledger_proofs = 7
        )))
        self.assertEqual(offchain_proof.pow_base(proof), base)
        # The nonce (field 4) is hashed last, so a node that looks for it hashes the base once.
        self.assertEqual(offchain_proof.proof_digest(proof), _blake(f"{base}|77"))


if __name__ == "__main__":
    unittest.main()
