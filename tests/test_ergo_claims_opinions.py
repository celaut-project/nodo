"""The on-chain claims about a pair of descriptor ids (#758), read with a fake explorer.

No network. The explorer search and the two lookups of a proof are replaced.
"""
import unittest
from unittest import mock

from tests.config_bootstrap import load_example_config

load_example_config()

from src.reputation_system.contracts.ergo import opinion_types  # noqa: E402
from src.reputation_system.contracts.ergo import opinions as ergo_opinions
from src.reputation_system.contracts.ergo.utils import ProofStanding
from tests.reputation_system.ergo_boxes import (
    R6_FALSE_FALSE,
    R6_OBJECT_DIGEST,
    R6_OBJECT_DIGEST_ID,
    proof_box,
)

LOCAL = "11" * 32 + ":" + "aa" * 32
OTHER = "11" * 32 + ":" + "bb" * 32
STRANGER = "11" * 32 + ":" + "cc" * 32
PROOF = "d4e7c77ca41e7a950cb6c46fcc5da4a91ae4021aceb718ba651f74b750ff4b2a"


def pair(first, second):
    return f"{first},{second}".encode()


def claim_box(first=LOCAL, second=OTHER, r4=None, box_id="b1", **kwargs):
    r4 = opinion_types.DESCRIPTOR_SUBSET_R4 if r4 is None else r4
    kwargs.setdefault("r5", pair(first, second))
    return proof_box(r4=r4, box_id=box_id, **kwargs)


class FakeExplorer:
    """Gives the boxes by R4, as the register search does. Records each search."""

    def __init__(self, boxes_by_r4, fail=False):
        self.boxes_by_r4 = boxes_by_r4
        self.fail = fail
        self.registers = []

    def search(self, api_url, template_hash, registers, page_size=100, max_boxes=2000):
        self.registers.append(dict(registers))
        if self.fail:
            raise RuntimeError("explorer down")
        yield from self.boxes_by_r4.get(registers["R4"], [])


class Chain(ergo_opinions._Chain):
    def __init__(self, *a, **k):
        super().__init__("http://explorer.invalid")

    def standing(self, token_id):
        return ProofStanding(assigned_amount=4, reserved_amount=0, burned_nanoerg=2 * 10 ** 9)

    def block_time(self, block_id):
        return 1_800_000_000


class ClaimsOpinionsTests(unittest.TestCase):
    def read(self, boxes_by_r4, local=(LOCAL,), fail=False):
        fake = FakeExplorer(boxes_by_r4, fail=fail)
        with mock.patch.object(ergo_opinions, "iter_unspent_boxes_by_registers", fake.search), \
             mock.patch.object(ergo_opinions, "_Chain", Chain), \
             mock.patch.object(ergo_opinions, "explorer_api_url", lambda: "http://x"):
            self.fake = fake
            return ergo_opinions.claims_opinions(set(local))

    def test_a_box_that_names_a_local_formal_is_a_claim(self):
        found = self.read({opinion_types.DESCRIPTOR_SUBSET_R4.hex(): [claim_box(amount=3)]})
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].type_name, found[0].first, found[0].second),
                         ("descriptor-subset", LOCAL, OTHER))
        self.assertEqual((found[0].opinion.amount, found[0].opinion.assigned_amount), (3, 4))
        self.assertEqual(found[0].opinion.burned_nanoerg, 2 * 10 ** 9)

    def test_the_search_is_by_r4_only_once_for_each_type(self):
        self.read({})
        self.assertEqual(
            sorted(r["R4"] for r in self.fake.registers),
            sorted(opinion_types.R4_OF_TYPE[t].hex() for t in opinion_types.PAIR_OBJECT_TYPES),
        )
        for registers in self.fake.registers:
            self.assertEqual(list(registers), ["R4"])

    def test_the_second_id_can_be_the_local_one(self):
        found = self.read({opinion_types.DESCRIPTOR_SUBSET_R4.hex(): [claim_box(OTHER, LOCAL)]})
        self.assertEqual(len(found), 1)

    def test_a_box_with_no_local_formal_is_dropped(self):
        found = self.read({opinion_types.DESCRIPTOR_SUBSET_R4.hex(): [claim_box(OTHER, STRANGER)]})
        self.assertEqual(found, [])

    def test_a_box_in_mode_digest_is_skipped(self):
        box = claim_box(r5=b"\x01" * 32, r6=R6_OBJECT_DIGEST)
        self.assertEqual(self.read({opinion_types.DESCRIPTOR_SUBSET_R4.hex(): [box]}), [])

    def test_a_box_in_mode_id_is_a_declared_claim(self):
        box = claim_box(r6="3d55000001", r9=b"\x02" * 32)
        found = self.read({opinion_types.DESCRIPTOR_SUBSET_R4.hex(): [box]})
        self.assertEqual(len(found), 1)
        self.assertIsNone(found[0].opinion.content)

    def test_a_box_that_breaks_the_rule_of_the_object_is_dropped(self):
        for bad in (b"not ids", pair(LOCAL, LOCAL), pair(LOCAL, "22" * 32 + ":" + "bb" * 32)):
            box = claim_box(r5=bad)
            self.assertEqual(
                self.read({opinion_types.DESCRIPTOR_SUBSET_R4.hex(): [box]}), [], bad)

    def test_a_synonym_with_unsorted_ids_is_dropped(self):
        low, high = sorted([LOCAL, OTHER])
        box = claim_box(high, low, r4=opinion_types.DESCRIPTOR_SYNONYM_R4)
        self.assertEqual(self.read({opinion_types.DESCRIPTOR_SYNONYM_R4.hex(): [box]},
                                   local=(LOCAL, OTHER)), [])

    def test_a_box_of_another_contract_or_type_is_dropped(self):
        foreign = claim_box(ergo_tree="19aa")
        wrong_type = claim_box(box_id="b2", r4=opinion_types.PLAIN_TEXT_R4)
        found = self.read({opinion_types.DESCRIPTOR_SUBSET_R4.hex(): [foreign, wrong_type]})
        self.assertEqual(found, [])

    def test_one_box_counts_once(self):
        key = opinion_types.DESCRIPTOR_SUBSET_R4.hex()
        found = self.read({key: [claim_box(), claim_box()]})
        self.assertEqual(len(found), 1)

    def test_an_unreachable_explorer_raises(self):
        # The caller keeps the stored claims. An empty list would say "no claim".
        with mock.patch.object(ergo_opinions, "iter_unspent_boxes_by_address",
                               side_effect=RuntimeError("down")):
            with self.assertRaises(RuntimeError):
                self.read({}, fail=True)

    def test_no_local_formal_means_no_request(self):
        with mock.patch.object(ergo_opinions, "iter_unspent_boxes_by_registers", side_effect=AssertionError):
            self.assertEqual(ergo_opinions.claims_opinions(set()), [])
        self.fake = FakeExplorer({})
        self.assertEqual(self.fake.registers, [])


class ClaimReaderEntryTests(unittest.TestCase):
    def test_the_claim_reader_is_apart_from_the_reader_by_node(self):
        from src.reputation_system.envs import LEDGER
        from src.reputation_system.interface import _claim_readers, _opinion_readers

        self.assertIs(_claim_readers()[LEDGER], ergo_opinions.claims_opinions)
        self.assertIsNot(_opinion_readers()[LEDGER], ergo_opinions.claims_opinions)


if __name__ == "__main__":
    unittest.main()
