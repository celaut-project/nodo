"""The caches that keep messages of other parties have a limit in bytes, and keep each
large descriptor one time (``src/utils/byte_cache.py``)."""
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from src.identity import statement_signature  # noqa: E402
from src.utils import byte_cache  # noqa: E402
from src.utils.cost_functions import peer_quotes  # noqa: E402
from src.utils.formal_parts import parts_of  # noqa: E402
from src.utils.tools.query_cache import HIT, MISS, QueryCache  # noqa: E402

TEXT = 100_000
LIMIT = 350_000


def _descriptor(fill: str) -> celaut.Descriptor:
    descriptor = celaut.Descriptor()
    parts_of(descriptor).add().text = (fill * TEXT).encode()[:TEXT]
    return descriptor


def _signed(fill: str, seconds: int = 0, signer: bytes = b"") -> celaut.Signed:
    """A ``Signed`` whose bibliography has one large text. The caches verify nothing."""
    body = celaut.Signed.Body(
        content=celaut.EstimatedCost(maintenance_seconds_loop=seconds).SerializeToString(),
        bibliography=[_descriptor(fill)], signer=signer)
    return celaut.Signed(body=body.SerializeToString(), signature=b"s" * 64)


def _local(seconds: int) -> celaut.EstimatedCost:
    return celaut.EstimatedCost(maintenance_seconds_loop=seconds)


class PackTests(unittest.TestCase):

    def test_the_same_bytes_come_back(self):
        value = (_signed("a", 1), {"p": _local(2)}, (_descriptor("b"), _descriptor("")), None, 7)

        back = byte_cache.unpack(byte_cache.pack(value))

        self.assertEqual(back, value)
        self.assertEqual(back[0].SerializeToString(), value[0].SerializeToString())
        self.assertIsNot(back[0], value[0])

    def test_one_text_counts_one_time(self):
        cache = byte_cache.ByteLRU()
        for i in range(20):
            cache[i] = byte_cache.pack(_signed("a", i))

        self.assertLess(cache.bytes_held, TEXT + 20 * 200)
        cache.clear()
        self.assertEqual(cache.bytes_held, 0)

    def test_a_replaced_entry_does_not_count(self):
        cache = byte_cache.ByteLRU()
        cache["k"] = byte_cache.pack(_signed("a"))
        cache["k"] = byte_cache.pack(_signed("b"))

        self.assertLess(cache.bytes_held, TEXT + 200)


@patch.object(byte_cache, "MAX_BYTES", LIMIT)
class PeerQuoteTests(unittest.TestCase):

    def setUp(self):
        peer_quotes._quotes.clear()
        self.addCleanup(peer_quotes._quotes.clear)

    def test_the_oldest_quotes_go_when_the_bytes_are_over_the_limit(self):
        for i, fill in enumerate("abcdefgh"):
            peer_quotes.remember("p", _local(i), _signed(fill, i))

        self.assertLessEqual(peer_quotes._quotes.bytes_held, LIMIT)
        self.assertIsNone(peer_quotes.signed("p", _local(0)))
        self.assertEqual(peer_quotes.signed("p", _local(7)), _signed("h", 7))

    def test_the_bytes_of_a_peer_do_not_remove_the_quotes_of_another_peer(self):
        peer_quotes.remember("other", _local(0), _signed("z"))
        for i, fill in enumerate("abcdefgh", 1):
            peer_quotes.remember("p", _local(i), _signed(fill, i))
        with patch.object(byte_cache, "MAX_BYTES", TEXT // 2):
            peer_quotes.remember("p", _local(9), _signed("i", 9))  # Larger than a share.

        self.assertEqual(peer_quotes.signed("other", _local(0)), _signed("z"))
        self.assertIsNone(peer_quotes.signed("p", _local(8)))

    def test_the_owner_that_holds_the_most_loses_first_over_the_total_limit(self):
        with patch.object(byte_cache, "MAX_TOTAL_BYTES", LIMIT):
            peer_quotes.remember("small", _local(100), _signed("z"))
            for i, fill in enumerate("abcdefgh"):
                peer_quotes.remember(f"p{i % 2}", _local(i), _signed(fill, i))

        self.assertLessEqual(peer_quotes._quotes.bytes_held, LIMIT)
        self.assertEqual(peer_quotes.signed("small", _local(100)), _signed("z"))
        self.assertIsNone(peer_quotes.signed("p0", _local(0)))
        self.assertIsNotNone(peer_quotes.signed("p1", _local(7)))

    def test_many_owners_have_a_total_limit(self):
        with patch.object(byte_cache, "MAX_TOTAL_BYTES", LIMIT):
            for i, fill in enumerate("abcdefgh"):
                peer_quotes.remember(f"p{i}", _local(i + 1), _signed(fill, i + 1))

        self.assertLessEqual(peer_quotes._quotes.bytes_held, LIMIT)
        # Owners with equal bytes lose the oldest entry first.
        self.assertIsNone(peer_quotes.signed("p0", _local(1)))
        self.assertEqual(peer_quotes.signed("p7", _local(8)), _signed("h", 8))

    def test_a_very_large_entry_does_not_remove_the_entries_of_other_peers(self):
        large = celaut.Signed(body=celaut.Signed.Body(
            bibliography=[_descriptor(fill) for fill in "wxyz"]).SerializeToString())
        with patch.object(byte_cache, "MAX_TOTAL_BYTES", 2 * LIMIT):
            peer_quotes.remember("a", _local(1), _signed("a", 1))
            peer_quotes.remember("b", _local(2), _signed("b", 2))
            peer_quotes.remember("big", _local(3), large)
            peer_quotes.remember("c", _local(4), _signed("c", 4))

            for peer, seconds in (("a", 1), ("b", 2), ("big", 3), ("c", 4)):
                self.assertIsNotNone(peer_quotes.signed(peer, _local(seconds)), peer)

        # The large entries have a total of their own: they remove only each other.
        with patch.object(byte_cache, "MAX_TOTAL_BYTES", LIMIT):
            peer_quotes.remember("big2", _local(5), large)

        self.assertIsNone(peer_quotes.signed("big", _local(3)))
        for peer, seconds in (("a", 1), ("b", 2), ("big2", 5), ("c", 4)):
            self.assertIsNotNone(peer_quotes.signed(peer, _local(seconds)), peer)

    def test_a_shared_text_counts_one_time_for_the_total(self):
        with patch.object(byte_cache, "MAX_TOTAL_BYTES", LIMIT):
            for i in range(8):
                peer_quotes.remember(f"p{i}", _local(i + 1), _signed("a", i + 1))

        self.assertGreater(peer_quotes._quotes.bytes_held, LIMIT)
        self.assertLess(peer_quotes._quotes.unique_bytes, 2 * TEXT)
        self.assertEqual(len(peer_quotes._quotes), 8)
        peer_quotes._quotes.clear()
        self.assertEqual(peer_quotes._quotes.unique_bytes, 0)

    def test_quotes_with_the_same_texts_all_stay(self):
        for i in range(30):
            peer_quotes.remember("p", _local(i), _signed("a", i))

        self.assertEqual(peer_quotes.signed("p", _local(0)), _signed("a", 0))

    def test_a_quote_larger_than_the_limit_stays_until_the_next_one(self):
        with patch.object(byte_cache, "MAX_BYTES", TEXT // 2):
            peer_quotes.remember("p", _local(1), _signed("a", 1))
            self.assertIsNotNone(peer_quotes.signed("p", _local(1)))
            peer_quotes.remember("p", _local(2), _signed("b", 2))
            self.assertIsNone(peer_quotes.signed("p", _local(1)))

    def test_a_taken_offer_does_not_keep_its_body(self):
        offer = celaut.Signed(body=celaut.Signed.Body(
            content=celaut.EstimatedCost(valid_until=2 ** 40).SerializeToString(),
            bibliography=[_descriptor("a")]).SerializeToString())
        with patch.dict(peer_quotes._claimed, clear=True):
            self.assertTrue(peer_quotes.claim("p", offer))
            self.assertFalse(peer_quotes.claim("p", offer))
            (_, kept), = peer_quotes._claimed
            self.assertEqual(len(kept), 32)


@patch.object(byte_cache, "MAX_BYTES", LIMIT)
class SignedPageTests(unittest.TestCase):

    def setUp(self):
        statement_signature._SIGNED_PAGES.clear()
        self.addCleanup(statement_signature._SIGNED_PAGES.clear)

    @staticmethod
    def _page(number: int) -> celaut.BalanceStatement:
        return celaut.BalanceStatement(receipts=[celaut.Signed(signature=bytes([number]))])

    def test_the_oldest_pages_go_when_the_bytes_are_over_the_limit(self):
        for i, fill in enumerate("abcdefgh"):
            statement_signature.remember(_signed(fill, signer=b"p"), self._page(i))

        self.assertLessEqual(statement_signature._SIGNED_PAGES.bytes_held, LIMIT)
        self.assertIsNone(statement_signature.signed_of(self._page(0)))
        self.assertEqual(statement_signature.signed_of(self._page(7)), _signed("h", signer=b"p"))

    def test_the_bytes_of_a_peer_do_not_remove_the_pages_of_another_peer(self):
        statement_signature.remember(_signed("z", signer=b"o"), self._page(100))
        for i, fill in enumerate("abcdefgh"):
            statement_signature.remember(_signed(fill, signer=b"p"), self._page(i))

        self.assertEqual(statement_signature.signed_of(self._page(100)), _signed("z", signer=b"o"))
        self.assertIsNone(statement_signature.signed_of(self._page(0)))


@patch.object(byte_cache, "MAX_BYTES", LIMIT)
class QueryCacheTests(unittest.TestCase):

    def test_remembered_answers_have_a_limit_in_bytes(self):
        cache = QueryCache()
        for fill in "abcdefgh":
            cache.remember(f"n:{fill}", (_local(1), _signed(fill)), 60)

        self.assertLessEqual(cache._entries.bytes_held, LIMIT)
        self.assertEqual(cache.recall("n:a"), (MISS, None))
        self.assertEqual(cache.recall("n:h"), (HIT, (_local(1), _signed("h"))))

    def test_computed_answers_have_a_limit_in_bytes(self):
        cache = QueryCache()
        for fill in "abcdefgh":
            answer = (_local(1), (_descriptor(fill),))
            self.assertIs(cache.get_or_compute(f"n:{fill}", 60, lambda: answer), answer)

        self.assertLessEqual(cache._entries.bytes_held, LIMIT)
        self.assertEqual(cache.begin("n:h"), (HIT, (_local(1), (_descriptor("h"),))))
        self.assertEqual(cache.begin("n:a")[0], MISS)


if __name__ == "__main__":
    unittest.main()
