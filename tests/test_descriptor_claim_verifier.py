"""The verifier of the derivation of descriptor claims (#758)."""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.database.migrate import TABLES, INDEXES
    from src.database.sql_connection import SQLConnection
    from src.utils import descriptor_claims as dc
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

NAMES = ("descriptor_claim", "descriptor_claim_basis", "descriptor_claim_source")


def _descriptor(*parts):
    """A descriptor from text (bytes) and references (int)."""
    d = celaut_pb2.Descriptor()
    for part in parts:
        if isinstance(part, int):
            d.formal.add().ref = part
        else:
            d.formal.add().text = part
    return d


def _id(descriptor, bibliography):
    return descriptor_file.formal_id(descriptor_file.formal_text(descriptor, bibliography))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class VerifierTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-verifier-", suffix=".db")
        os.close(handle)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        cursor = self.connection.cursor()
        for name in NAMES:
            cursor.execute(TABLES[name])
        for index in INDEXES:
            if "descriptor_claim" in index:
                cursor.execute(index)
        self.connection.commit()
        self.sql = SQLConnection()
        patch = mock.patch.object(type(self.sql), "_connection", self.connection)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(os.unlink, self.path)
        self.addCleanup(self.connection.close)
        dc._WAITING.clear()
        self.addCleanup(dc._WAITING.clear)

        # Two leaves, and two formals that name them. B is A with the leaf one replaced.
        leaf_one, leaf_two = _descriptor(b"leaf one"), _descriptor(b"leaf two")
        self.bibliography = [leaf_one, leaf_two,
                             _descriptor(b"name=", 0), _descriptor(b"name=", 1)]
        self.l1 = _id(leaf_one, self.bibliography)
        self.l2 = _id(leaf_two, self.bibliography)
        self.a = _id(self.bibliography[2], self.bibliography)   # the remote formal
        self.b = _id(self.bibliography[3], self.bibliography)   # the local formal
        self.local = {self.b}

    def content(self, *pairs, origin=None):
        lines = [f"from={origin or self.a}"] + sorted(f"{o}={n}" for o, n in pairs)
        return "\n".join(lines).encode()

    def verify(self, content=None, **kw):
        content = self.content((self.l1, self.l2)) if content is None else content
        return dc.verify_derivation(self.a, self.b, content, self.bibliography,
                                    self.local, sql=self.sql, **kw)

    def accept_pair(self, source=dc.OPERATOR):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, source, sql=self.sql)

    def test_a_derived_claim_is_accepted_with_its_basis_and_source(self):
        self.accept_pair()
        self.assertEqual(self.verify(), dc.VERIFIED)
        for kind in dc.KINDS:
            claim = self.sql.get_descriptor_claim(self.a, self.b, kind)
            self.assertEqual(claim["trust"], dc.DERIVED)
            sources = self.sql.get_descriptor_claim_sources(self.a, self.b, kind)
            self.assertEqual([s["source"] for s in sources], [dc.DERIVATION])
        basis = self.sql.list_descriptor_claim_basis()
        self.assertEqual(len(basis), 3)
        self.assertEqual({(r["pair_remote_id"], r["pair_local_id"], r["pair_kind"])
                          for r in basis}, {(self.l1, self.l2, dc.EQUAL)})

    def test_a_claim_with_a_pair_that_is_not_accepted_waits_and_then_passes(self):
        self.assertEqual(self.verify(), dc.WAITING)
        self.assertEqual(dc.waiting_claims(), [(self.a, self.b)])
        self.assertEqual(self.sql.list_descriptor_claims(), [])
        self.accept_pair()    # the new claim makes the waiting claim pass
        self.assertEqual(dc.waiting_claims(), [])
        self.assertEqual(len(self.sql.list_descriptor_claims()), 1 + 3)

    def test_a_chain_of_waiting_claims_passes_in_one_retry(self):
        # The pair of the claim is a derived claim that waits for a root claim.
        l3 = _descriptor(b"leaf three")
        bibliography = self.bibliography + [l3, _descriptor(b"top=", 4), _descriptor(b"top=", 0)]
        top_a = _id(bibliography[5], bibliography)
        top_b = _id(bibliography[6], bibliography)
        l3_id = _id(l3, bibliography)
        # top_b is top_a with the leaf three replaced by the leaf one.
        content = f"from={top_a}\n{l3_id}={self.l1}".encode()
        self.assertEqual(dc.verify_derivation(
            top_a, top_b, content, bibliography, {top_b}, sql=self.sql), dc.WAITING)
        self.assertEqual(self.verify(), dc.WAITING)
        dc.add_claim(l3_id, self.l1, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.accept_pair()
        self.assertEqual(dc.waiting_claims(), [])
        self.assertIsNotNone(self.sql.get_descriptor_claim(top_a, top_b, dc.EQUAL))
        self.assertIsNotNone(self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL))

    def test_a_changed_byte_is_refused(self):
        self.accept_pair()
        bad = _descriptor(b"name!", 1)
        bibliography = self.bibliography[:3] + [bad]
        self.local = {_id(bad, bibliography)}
        result = dc.verify_derivation(
            self.a, next(iter(self.local)), self.content((self.l1, self.l2)),
            bibliography, self.local, sql=self.sql)
        self.assertEqual(result, dc.REFUSED)
        self.assertEqual(self.sql.get_descriptor_claim(self.a, next(iter(self.local)),
                                                       dc.EQUAL), None)

    def test_a_replacement_that_misses_a_place_is_refused(self):
        self.accept_pair()
        self.assertEqual(self.verify(self.content()), dc.REFUSED)

    def test_the_content_must_follow_the_rule(self):
        self.accept_pair()
        pairs = f"{self.l1}={self.l2}"
        for content in (b"", ):
            self.assertEqual(self.verify(content), dc.NO_DERIVATION)
        for content in (
                pairs.encode(),                                    # no from line
                f"from={self.a}\n{pairs}\n".encode(),              # byte 10 at the end
                f"from={self.a}\n{pairs}\n{pairs}".encode(),       # a line twice
                f"from={self.l1}\n{pairs}".encode(),               # from is not in the object
                f"from={self.a}\n{self.l1}={self.l2}x".encode(),   # a wrong line
                b"from=\xff"):
            self.assertEqual(self.verify(content), dc.REFUSED, content)

    def test_the_lines_must_be_sorted(self):
        l3 = _id(_descriptor(b"x"), [])
        lines = sorted([f"{self.l1}={self.l2}", f"{l3}={self.l2}"], reverse=True)
        content = "\n".join([f"from={self.a}"] + lines).encode()
        self.assertEqual(self.verify(content), dc.REFUSED)

    def test_two_local_formals_or_none_are_refused(self):
        self.accept_pair()
        self.local = {self.a, self.b}
        self.assertEqual(self.verify(), dc.REFUSED)
        self.local = set()
        self.assertEqual(self.verify(), dc.REFUSED)

    def test_a_derivation_cannot_merge_two_local_formals(self):
        self.accept_pair()
        other = "0" * 64 + ":" + "1" * 64
        self.assertTrue(self.sql.insert_descriptor_claim(self.a, other, dc.EQUAL, "root"))
        self.assertEqual(self.verify(), dc.REFUSED)
        self.assertIsNone(self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL))

    def test_a_second_source_keeps_the_grade_of_the_strongest(self):
        self.accept_pair()
        self.assertEqual(self.verify(), dc.VERIFIED)
        dc.add_claim(self.a, self.b, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.assertEqual(self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL)["trust"],
                         dc.ROOT)

    def test_the_replacement_is_one_pass(self):
        pairs = [(self.l1, self.l2), (self.l2, self.l1)]
        self.assertEqual(dc.apply_pairs(f"{self.l1} {self.l2}".encode(), pairs),
                         f"{self.l2} {self.l1}".encode())

    def test_a_failed_basis_write_removes_the_derived_claims(self):
        self.accept_pair()
        with mock.patch.object(type(self.sql), "put_descriptor_claim_basis",
                               return_value=False):
            self.assertEqual(self.verify(), dc.REFUSED)
        for kind in dc.KINDS:
            self.assertIsNone(self.sql.get_descriptor_claim(self.a, self.b, kind))
        self.assertEqual([r for r in self.sql.list_descriptor_claim_sources()
                          if r["source"] == dc.DERIVATION], [])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])

    def test_waiting_list_is_bounded(self):
        # The pair of each claim is not accepted, so both claims wait.
        with mock.patch.object(dc, "MAX_WAITING", 1):
            first = self.content((self.l1, self.l2))
            second = self.content((self.l2, self.l1), origin=self.b)
            self.assertEqual(self.verify(first), dc.WAITING)
            self.assertEqual(self.verify(second), dc.WAITING)
            self.assertEqual(list(dc._WAITING), [(self.a, self.b, second)])


if __name__ == "__main__":
    unittest.main()
