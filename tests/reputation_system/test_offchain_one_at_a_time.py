"""The scores read the kept proofs one at a time: a proof can have many MB."""
import gc
import os
import tracemalloc
import unittest
from unittest.mock import patch

from tests.own_process import in_own_process
from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, NOW, _Db, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    from src.reputation_system import offchain_indexer, offchain_proof


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OneProofAtATimeTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        for _ in range(5):
            publisher = _Signer()
            self.add_peer(publisher.peer_id)
            kept = _proof(publisher, [_score("ab" * 32, 40)], NOW)
            self.sql.store_offchain_proof(publisher.peer_id, NOW,
                                          kept.signed.SerializeToString())
        del kept

    def test_a_proof_is_read_when_its_turn_comes(self):
        from src.database import sql_connection

        with patch.object(sql_connection, "_open", wraps=sql_connection._open) as read:
            rows = self.sql.get_offchain_proofs()
            next(rows)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(len(list(rows)), 4)

    @in_own_process
    def test_the_memory_of_the_walk_does_not_grow_with_the_number_of_proofs(self):
        from protos import celaut_pb2

        size = 4 * 1024 * 1024
        for n in range(8):
            self.sql.store_offchain_proof(
                f"big-{n}", NOW, celaut_pb2.Signed(body=celaut_pb2.Signed.Body(
                    content=os.urandom(size)).SerializeToString()).SerializeToString())
        tracemalloc.start()
        try:
            read = sum(row["proof"].body_length > size for row in self.sql.get_offchain_proofs())
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

        self.assertEqual(read, 8)
        self.assertLess(peak, 4 * size)

    def test_a_proof_that_is_deleted_before_its_turn_is_not_given(self):
        rows = self.sql.get_offchain_proofs()
        first = next(rows)["publisher"]
        self.sql.delete_offchain_proofs_except([first])

        self.assertEqual(list(rows), [])

    def test_refresh_does_not_hold_the_proofs_that_it_read(self):
        real = offchain_proof.read
        alive = []

        def counting(*args, **kwargs):
            gc.collect()
            alive.append(sum(type(o) is offchain_proof.Kept for o in gc.get_objects()))
            return real(*args, **kwargs)

        with patch.object(offchain_proof, "read", side_effect=counting), \
                patch.object(offchain_proof, "max_proof_age_seconds", return_value=0), \
                patch("src.reputation_system.onchain_indexer.local_scores", return_value={}):
            rows = offchain_indexer.refresh()

        self.assertEqual(rows, 5)
        self.assertEqual(len(alive), 5)
        self.assertLessEqual(max(alive) - alive[0], 1)


if __name__ == "__main__":
    unittest.main()
