"""The consumers of a descriptor (reputation, ledger) compare formals by structure.

A descriptor on the wire has references into the bibliography of its artifact, and the
writer chooses the order of that bibliography. These tests write the same descriptor in two
bibliographies and check that the readers find it in both.
"""
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.database import ledger
    from src.identity import signed as signed_mod
    from src.reputation_system import fault_proofs, offchain_proof
    from src.reputation_system.contracts.ergo import opinion_types
    from src.reputation_system.reasons import Reason
    from src.utils import descriptor_file, ledger_descriptors
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _in_bibliography(descriptor, *others):
    """``descriptor`` as a wire descriptor, with its bibliography. ``others`` are written
    first, so that the indexes of the bibliography are not the indexes of the catalog."""
    holder = celaut_pb2.FaultEvidence(reason=descriptor)
    extra = [celaut_pb2.FaultEvidence(reason=other) for other in others]
    bibliography = signed_mod.signed_bibliography(extra + [holder])
    return holder.reason, list(bibliography)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReasonTests(unittest.TestCase):

    def test_a_reason_is_known_in_any_bibliography(self):
        for reason in (Reason.KILLED_WITH_MU, Reason.STATEMENT_INCONSISTENT):
            catalog = fault_proofs.reason_descriptor(reason)
            wire, bibliography = _in_bibliography(catalog)
            other, other_bibliography = _in_bibliography(
                catalog, fault_proofs.reason_descriptor(Reason.MAINTENANCE_OVERCHARGED))
            with self.subTest(reason=reason):
                self.assertEqual(fault_proofs.reason_of(catalog), reason)
                self.assertEqual(fault_proofs.reason_of(wire, bibliography), reason)
                self.assertEqual(fault_proofs.reason_of(other, other_bibliography), reason)

    def test_tags_and_prose_do_not_count(self):
        catalog = fault_proofs.reason_descriptor(Reason.KILLED_WITH_MU)
        copy = celaut_pb2.Descriptor(tags=["other"], prose="Other words.", formal=catalog.formal)
        self.assertEqual(fault_proofs.reason_of(copy), Reason.KILLED_WITH_MU)

    def test_another_reason_a_missing_formal_and_a_wrong_bibliography_are_not_known(self):
        catalog = fault_proofs.reason_descriptor(Reason.KILLED_WITH_MU)
        wire, bibliography = _in_bibliography(catalog)
        self.assertEqual(fault_proofs.reason_of(celaut_pb2.Descriptor(tags=["killed-with-mu"])), "")
        self.assertEqual(fault_proofs.reason_of(wire, []), "")
        self.assertEqual(fault_proofs.reason_of(wire, bibliography[:1]), "")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TypeTests(unittest.TestCase):

    def test_an_opinion_type_is_known_in_any_bibliography(self):
        for name in (opinion_types.CELAUT_NODE, opinion_types.CELAUT_NODE_FAULT):
            catalog = opinion_types.descriptor_of(name)
            wire, bibliography = _in_bibliography(
                catalog, fault_proofs.reason_descriptor(Reason.KILLED_WITH_MU))
            with self.subTest(name=name):
                self.assertEqual(opinion_types.type_of_descriptor(catalog), name)
                self.assertEqual(opinion_types.type_of_descriptor(wire, bibliography), name)
                self.assertEqual(offchain_proof.type_name_of(wire, bibliography), name)

    def test_a_text_that_only_looks_like_a_type_is_not_one(self):
        descriptor = celaut_pb2.Descriptor()
        descriptor.formal.add().text = b"x"
        self.assertIsNone(opinion_types.type_of_descriptor(descriptor))
        self.assertIsNone(opinion_types.type_of_descriptor(celaut_pb2.Descriptor()))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerTests(unittest.TestCase):

    def _movement(self, wire: bool):
        movement = ledger.movement_message("ab" * 32, 2, 7, -10, 490, "child_start",
                                           ledger.instance_ref("tok"), {"rows": "3"})
        if not wire:
            return movement, None
        statement = celaut_pb2.BalanceStatement(movements=[movement])
        bibliography = signed_mod.signed_bibliography(
            [celaut_pb2.FaultEvidence(reason=fault_proofs.reason_descriptor(Reason.KILLED_WITH_MU)),
             statement])
        return statement.movements[0], list(bibliography)

    def test_the_kind_is_found_in_any_bibliography(self):
        catalog, _ = self._movement(False)
        wire, bibliography = self._movement(True)
        self.assertEqual(ledger.kind_of(catalog.kind), ("child_start", {"rows": "3"}))
        self.assertEqual(ledger.kind_of(wire.kind, bibliography), ("child_start", {"rows": "3"}))
        self.assertEqual(ledger.kind_of(wire.kind, []), ("", {"rows": "3"}))

    def test_the_hash_of_a_movement_does_not_depend_on_the_bibliography(self):
        catalog, _ = self._movement(False)
        wire, bibliography = self._movement(True)
        self.assertNotEqual(catalog.SerializeToString(), wire.SerializeToString())
        self.assertEqual(ledger.message_hash(catalog), ledger.message_hash(wire, bibliography))

    def test_the_catalog_form_of_a_statement_keeps_the_hash(self):
        wire, bibliography = self._movement(True)
        statement = celaut_pb2.BalanceStatement(movements=[wire])
        form = ledger.to_catalog_form(statement, bibliography)
        self.assertEqual(ledger.message_hash(form.movements[0]),
                         ledger.message_hash(wire, bibliography))
        self.assertEqual(ledger.kind_of(form.movements[0].kind), ("child_start", {"rows": "3"}))

    def test_two_payment_ledgers_are_the_same_by_structure(self):
        ours = ledger_descriptors.bitcoin_payment_ledger()
        wire, bibliography = _in_bibliography(ours)
        same = ledger_descriptors.same_payment_ledger
        self.assertTrue(same(ours, ours))
        self.assertTrue(same(wire, ours, bibliography, None))
        self.assertFalse(same(wire, ours, [], None))
        self.assertFalse(same(ours, ledger_descriptors.ergo_payment_ledger()))
        self.assertFalse(same(ours, celaut_pb2.Descriptor(tags=list(ours.tags))))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ProofTests(unittest.TestCase):

    def test_a_signed_proof_keeps_the_bibliography_of_its_reports(self):
        from tests.reputation_system.test_offchain_reputation import _Signer
        signer = _Signer()
        evidence = celaut_pb2.FaultEvidence(
            reason=fault_proofs.reason_descriptor(Reason.KILLED_WITH_MU))
        proof = celaut_pb2.ReputationProof(ts=1)
        proof.opinions.add(
            type=offchain_proof.fault_type(), object=bytes.fromhex(signer.peer_id), amount=1,
            content=evidence.SerializeToString())
        catalog_content = proof.opinions[0].content
        with signer:
            kept = offchain_proof.sign(proof)
        self.assertEqual(proof.opinions[0].content, catalog_content)  # the caller's proof is as it was
        for read in (kept, offchain_proof.read(kept.signed), offchain_proof.read(kept.signed, verify=False)):
            opinion = read.opinions[0]
            self.assertEqual(read.type_name(opinion), offchain_proof.FAULT_TYPE)
            content = celaut_pb2.FaultEvidence.FromString(opinion.content)
            self.assertEqual(fault_proofs.reason_of(content.reason, read.bibliography),
                             Reason.KILLED_WITH_MU)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PaymentDeclarationTests(unittest.TestCase):
    """A payment ledger and a payment protocol are equal in any bibliography."""

    def _wire(self, contract, *others):
        extra = [celaut_pb2.Contract(ledger=o) for o in others]
        bibliography = signed_mod.signed_bibliography(extra + [contract])
        return list(bibliography)

    def test_the_same_declaration_in_two_bibliographies_is_equal(self):
        from src.utils.payment_protocol import (
            protocol_hash, same_payment_protocol)
        ledger = ledger_descriptors.ergo_payment_ledger()
        protocol = ledger_descriptors.ergo_payment_protocol()
        one = celaut_pb2.Contract(ledger=ledger, protocol=protocol)
        two = celaut_pb2.Contract(ledger=ledger, protocol=protocol)
        first = self._wire(one)
        second = self._wire(two, ledger_descriptors.bitcoin_payment_ledger())
        self.assertTrue(ledger_descriptors.same_payment_ledger(
            one.ledger, two.ledger, first, second))
        self.assertTrue(same_payment_protocol(one.protocol, two.protocol, first, second))
        self.assertEqual(protocol_hash(one.protocol, first), protocol_hash(two.protocol, second))
        self.assertEqual(protocol_hash(one.protocol, first), protocol_hash(protocol))

    def test_a_reference_without_a_bibliography_is_not_equal(self):
        ledger = ledger_descriptors.ergo_payment_ledger()
        contract = celaut_pb2.Contract(ledger=ledger)
        self._wire(contract)
        self.assertFalse(ledger_descriptors.same_payment_ledger(contract.ledger, ledger, []))

    def test_the_protocols_of_two_chains_are_not_equal(self):
        from src.utils.payment_protocol import protocol_hash, same_payment_protocol
        ergo = ledger_descriptors.ergo_payment_protocol()
        bitcoin = ledger_descriptors.bitcoin_payment_protocol()
        self.assertFalse(same_payment_protocol(ergo, bitcoin))
        self.assertNotEqual(protocol_hash(ergo), protocol_hash(bitcoin))


if __name__ == "__main__":
    unittest.main()
