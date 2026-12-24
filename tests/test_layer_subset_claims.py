"""The claims of the table in the comparison of layers (#758).

``layer_subset`` accepts a claim in the right direction. ``same_layer_protocol`` accepts a
claim ``equal``. ``compatible_layers`` and ``compare_layer_stacks`` stay exact.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config

    load_example_config()

    from protos import celaut_pb2 as celaut
    from src.identity import transport_stack as ts
    from src.utils import descriptor_claims as claims
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _descriptor(formal):
    descriptor = celaut.Descriptor()
    descriptor.parts.add().text = formal
    return descriptor


def _id(descriptor):
    return descriptor_file.local_hash(descriptor, [])


def _layer(descriptor, above=()):
    layer = celaut.Layer(protocol=descriptor)
    layer.above.extend(above)
    return layer


def _table(remote, local, kind):
    return {remote: [{"remote_id": remote, "local_id": local, "kind": kind}]}


@unittest.skipIf(IMPORT_ERROR, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ClaimsInComparisonTests(unittest.TestCase):
    def setUp(self):
        self.local = _descriptor(b"name=local")
        self.remote = _descriptor(b"name=remote")
        self.local_id, self.remote_id = _id(self.local), _id(self.remote)

    def _with(self, kind, remote_id=None, local_id=None):
        table = _table(remote_id or self.remote_id, local_id or self.local_id, kind)
        patcher = mock.patch.object(claims, "cached_claims", return_value=table)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _same(self, a, b, subset=False):
        return ts.same_layer_protocol(a, b, [], [], subset=subset)

    def _contained(self, a, b):
        return ts.layer_subset([_layer(a)], [_layer(b)], 0, [], [])

    def test_no_claim_means_not_the_same(self):
        with mock.patch.object(claims, "cached_claims", return_value={}):
            self.assertFalse(self._same(self.local, self.remote))
            self.assertFalse(self._contained(self.local, self.remote))

    def test_equal_claim_makes_the_same_protocol_in_both_orders(self):
        self._with(claims.EQUAL)
        self.assertTrue(self._same(self.local, self.remote))
        self.assertTrue(self._same(self.remote, self.local))

    def test_subset_claim_is_not_equal_without_the_flag(self):
        self._with(claims.LOCAL_SUBSET)
        self.assertFalse(self._same(self.local, self.remote))
        self.assertTrue(self._same(self.local, self.remote, subset=True))

    def test_the_two_subset_claims_are_the_same_protocol(self):
        rows = _table(self.remote_id, self.local_id, claims.LOCAL_SUBSET)
        with mock.patch.object(claims, "cached_claims", return_value=rows):
            self.assertFalse(self._same(self.local, self.remote))
        rows[self.remote_id] += _table(
            self.remote_id, self.local_id, claims.REMOTE_SUBSET)[self.remote_id]
        with mock.patch.object(claims, "cached_claims", return_value=rows):
            self.assertTrue(self._same(self.local, self.remote))
            self.assertTrue(self._same(self.remote, self.local))

    def test_local_subset_gives_the_local_layer_in_the_remote_one(self):
        self._with(claims.LOCAL_SUBSET)
        self.assertTrue(self._contained(self.local, self.remote))
        self.assertFalse(self._contained(self.remote, self.local))

    def test_remote_subset_gives_the_remote_layer_in_the_local_one(self):
        self._with(claims.REMOTE_SUBSET)
        self.assertTrue(self._contained(self.remote, self.local))
        self.assertFalse(self._contained(self.local, self.remote))

    def test_equal_claim_gives_subset_in_both_directions(self):
        self._with(claims.EQUAL)
        self.assertTrue(self._contained(self.local, self.remote))
        self.assertTrue(self._contained(self.remote, self.local))

    def test_a_claim_of_other_ids_does_not_match(self):
        self._with(claims.EQUAL, local_id="0" * 64)
        self.assertFalse(self._same(self.local, self.remote))

    def test_layers_above_use_the_claim_too(self):
        self._with(claims.LOCAL_SUBSET)
        base = _descriptor(b"name=base")
        ours = [_layer(base, [_layer(self.local)])]
        theirs = [_layer(base, [_layer(self.remote)])]
        self.assertTrue(ts.layer_subset(ours, theirs, 0, [], []))
        self.assertFalse(ts.layer_subset(theirs, ours, 0, [], []))

    def test_compatible_layers_and_the_report_stay_exact(self):
        self._with(claims.EQUAL)
        self.assertFalse(ts.compatible_layers(self.local, self.remote, [], []))
        report = ts.compare_layer_stacks(
            [self.local], [self.remote], [], [])
        self.assertEqual(report[0]["status"], "differs")


if __name__ == "__main__":
    unittest.main()
