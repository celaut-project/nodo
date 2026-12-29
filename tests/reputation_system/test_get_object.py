"""GetObject (#849) on a real gRPC server and client: the node serves the Signed of its
claims by digest, and a reader gets, checks, keeps and weighs the one of another node."""
import hashlib
import os
import threading
import time
import unittest
from concurrent import futures
from unittest import mock

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, NOW, _Db, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    import grpc
    from bee_rpc.client import Dir, generate_random_dir

    from protos import celaut_pb2, celaut_pb2_grpc
    from protos.gateway_bee import rpc_output
    from src.gateway import client_pow, gateway
    from src.manager import manager
    from src.gateway.iterables import get_object_iterable
    from src.reputation_system import (
        claim_fetch, claim_publication, offchain_limits, offchain_proof, onchain_credit,
        onchain_indexer)
    from src.reputation_system.contracts.ergo import claim_box, opinion_types
    from src.reputation_system.contracts.ergo import opinions as ergo_opinions
    from src.reputation_system.contracts.ergo.utils import ProofStanding
    from src.utils.bee_client import BeeClient
    from src.utils.hashing import BLAKE2B_ID, SHA3_256_ID
    from tests.reputation_system.claim_objects import key, pair
    from tests.reputation_system.ergo_boxes import PROOF, R6_OBJECT_DIGEST, proof_box

    A, B = key("a"), key("b")
    SYNONYM, SUBSET = opinion_types.DESCRIPTOR_SYNONYM, opinion_types.DESCRIPTOR_SUBSET

ERG = 10 ** 9
PEERS = ["aa" * 32, "bb" * 32, "cc" * 32, "dd" * 32]


class _Chain:
    def __init__(self, api_url):
        self.api_url = api_url

    def standing(self, token_id):
        return ProofStanding(10, 0, 2 * ERG)

    def block_time(self, block_id):
        return NOW


def _published_dir(data):
    """``data`` as ``claim_publication.published`` gives it."""
    directory = generate_random_dir()
    path = os.path.join(directory, "object")
    with open(path, "wb") as f:
        f.write(data)
    return Dir(dir=path, _type=bytes)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class _Served(_Db, unittest.TestCase):
    """One real server. ``self.objects`` is what a peer publishes: ``None`` leaves the real
    lookup of the node in place."""

    objects = None

    def setUp(self):
        _Db.setUp(self)
        self.publisher = _Signer()
        offchain_limits.reset()
        claim_fetch.forget_misses()
        self.addCleanup(mock.patch.stopall)
        mock.patch("src.gateway.client_gate.require_caller",
                          side_effect=lambda context, client_id: client_id).start()
        self.asked = []
        if self.objects is not None:
            self.objects = {}
            mock.patch.object(claim_publication, "published",
                              side_effect=self._published).start()
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        celaut_pb2_grpc.add_GatewayServicer_to_server(gateway.Gateway(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, None)
        self.address = f"127.0.0.1:{port}"
        self.dialed = []
        mock.patch("src.identity.grpc_transport.peer_channel",
                   side_effect=self._channel).start()
        self.minting = mock.patch("src.manager.manager.get_client_id_on_other_peer",
                                  return_value="c")
        self.minting.start()

    def _published(self, wanted):
        self.asked.append(bytes(wanted.value))
        data = self.objects.get(bytes(wanted.value))
        return None if data is None else _published_dir(data)

    def _channel(self, peer_id):
        self.dialed.append(peer_id)
        return grpc.insecure_channel(self.address)

    def claim(self, type_name=None, first="a", second="b", ts=NOW):
        """``(digest, bytes)`` of a Signed with one claim of the publisher."""
        opinion = celaut_pb2.ReputationOpinion(
            type=opinion_types.descriptor_of(type_name or SUBSET),
            object=pair(first, second), amount=1, positive=True)
        data = claim_box.signed_bytes(_proof(self.publisher, [opinion], ts).signed)
        return hashlib.blake2b(data, digest_size=32).digest(), data

    def get(self, digest, type_id=None, max_bytes=None):
        with grpc.insecure_channel(self.address) as channel:
            return BeeClient.get_object(
                channel, celaut_pb2.Hash(type=type_id or BLAKE2B_ID, value=digest),
                client_id="c", timeout=30, max_bytes=max_bytes)

    def refused(self, *args, **kwargs):
        with self.assertRaises(grpc.RpcError) as caught:
            self.get(*args, **kwargs)
        return caught.exception.code()


class ServeTests(_Served):

    def own_claim(self):
        digest, data = self.claim()
        self.sql.store_claim_signed(digest.hex(), data)
        return digest, data

    def test_the_node_gives_the_signed_of_its_claim(self):
        digest, data = self.own_claim()
        self.assertEqual(self.get(digest), data)

    def test_a_large_object_goes_whole(self):
        data = bytes(range(256)) * 20000     # over one chunk of bee-rpc
        with mock.patch.object(claim_publication, "published",
                               return_value=_published_dir(data)):
            self.assertEqual(self.get(bytes(32)), data)

    def test_it_gives_nothing_else(self):
        digest, _data = self.own_claim()
        kept = _proof(self.publisher, [_score("ab" * 32, 1)])
        self.sql.store_offchain_proof(self.publisher.peer_id, NOW,
                                      kept.signed.SerializeToString())
        other, data = self.claim(SYNONYM)
        self.sql.store_fetched_claim(other.hex(), data, 1.0, 10, 10 ** 6)
        for wanted, type_id in ((bytes(32), None), (digest, SHA3_256_ID), (digest[:8], None),
                                (claim_box.signed_digest(kept.signed), None), (other, None)):
            self.assertEqual(self.refused(wanted, type_id), grpc.StatusCode.NOT_FOUND)

    def test_the_calls_and_the_bytes_of_a_client_have_a_limit(self):
        digest, data = self.own_claim()
        real = offchain_limits.setting
        for name, value, calls in (("OBJECT_CALLS_PER_CLIENT_PER_HOUR", 2, 2),
                                   ("PULL_BYTES_PER_CLIENT_PER_HOUR", len(data), 1),
                                   ("OBJECT_GLOBAL_CALLS_PER_MINUTE", 0, 0)):
            offchain_limits.reset()
            with self.subTest(name), mock.patch.object(
                    offchain_limits, "setting",
                    side_effect=lambda k: value if k == name else real(k)):
                for _ in range(calls):
                    self.assertEqual(self.get(digest), data)
                with self.assertRaises(grpc.RpcError):
                    self.get(digest)

    def test_the_reader_limits_the_size_of_the_answer(self):
        from bee_rpc.utils import MessageTooLarge

        digest, data = self.own_claim()
        with self.assertRaises(MessageTooLarge):
            self.get(digest, max_bytes=len(data) - 1)
        self.assertEqual(self.get(digest, max_bytes=len(data)), data)


class FetchTests(_Served):

    objects = {}

    def setUp(self):
        super().setUp()
        self.add_peer(PEERS[0])

    def fetched(self):
        return [b"".join(claim_box.signed_chunks(claim))
                for claim in self.sql.get_fetched_claims()]

    def test_it_keeps_a_claim_that_it_checked(self):
        digest, data = self.claim()
        self.objects[digest] = data
        self.assertEqual(claim_fetch.fetch([(digest, SUBSET)]), 1)
        self.assertEqual(self.fetched(), [data])
        self.assertEqual(claim_box.held_claims(), {(digest, SUBSET): (A, B)})

    def test_it_does_not_keep_bytes_with_another_digest_and_drops_the_peer(self):
        digest, _data = self.claim()
        other, data = self.claim(SYNONYM)
        self.objects.update({digest: data, other: data})
        self.assertEqual(claim_fetch.fetch([(digest, SUBSET), (other, SYNONYM)]), 0)
        self.assertEqual((self.fetched(), self.asked), ([], [digest]))

    def test_it_does_not_keep_a_signed_that_is_not_a_claim_of_the_box(self):
        digest, data = self.claim()
        signed = celaut_pb2.Signed.FromString(data)
        forged = celaut_pb2.Signed(body=signed.body, signature=bytes(len(signed.signature)))
        forged_digest = claim_box.signed_digest(forged)
        self.objects.update({digest: data, forged_digest: claim_box.signed_bytes(forged)})
        self.assertEqual(claim_fetch.fetch([(digest, SYNONYM), (forged_digest, SUBSET)]), 0)
        self.assertEqual(self.fetched(), [])

    def test_it_does_not_keep_a_signed_with_two_opinions(self):
        opinions = [celaut_pb2.ReputationOpinion(
            type=opinion_types.descriptor_of(SUBSET), object=pair("a", "b"), amount=1,
            positive=True), _score("ab" * 32, 1)]
        data = claim_box.signed_bytes(_proof(self.publisher, opinions, NOW).signed)
        digest = hashlib.blake2b(data, digest_size=32).digest()
        self.objects[digest] = data
        self.assertEqual(claim_fetch.fetch([(digest, SUBSET)]), 0)
        self.assertEqual(self.fetched(), [])

    def test_what_it_keeps_has_a_limit_and_credibility_decides(self):
        claims = [self.claim(ts=NOW - number) for number in range(4)]
        self.objects.update(dict(claims))
        size = max(len(data) for _, data in claims)
        keys = [(digest, SUBSET) for digest, _ in claims]
        for limit, value in (("MAX_FETCHED_BYTES", 2 * size), ("MAX_FETCHED_CLAIMS", 2)):
            with self.subTest(limit), mock.patch.object(claim_fetch, limit, value):
                self.sql.delete_fetched_claims_except(set())
                claim_fetch.forget_misses()
                credibility = dict(zip((d for d, _ in claims), (0.5, 0.2, 0.2, 0.9)))
                self.assertEqual(claim_fetch.fetch(keys[:2], credibility), 2)
                # The same credibility does not replace.
                self.assertEqual(claim_fetch.fetch(keys[2:3], credibility), 0)
                # More credibility replaces the lowest one.
                self.assertEqual(claim_fetch.fetch(keys[3:], credibility), 1)
                self.assertEqual(sorted(self.fetched()), sorted([claims[0][1], claims[3][1]]))

    def test_a_large_claim_fits_in_the_limit(self):
        self.assertGreaterEqual(claim_fetch.MAX_FETCHED_BYTES,
                                offchain_proof.DEFAULT_MAX_PROOF_BYTES)

    def test_a_peer_that_never_gives_a_client_does_not_hold_the_call(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def never(_self, request_iterator, context):
            release.wait(30)
            return iter(())

        self._fetch_within_the_deadline(never)

    def test_the_proof_of_work_of_a_peer_ends_at_the_deadline(self):
        def demand(_self, request_iterator, context):
            now = int(time.time())
            yield from BeeClient.respond(
                [celaut_pb2.PoWRequired(challenge="c", difficulty=client_pow.MAX_DIFFICULTY,
                                        issued_at=now, expires_at=now + 3600)],
                indices=rpc_output("GenerateClient"))

        self._fetch_within_the_deadline(demand)

    def _fetch_within_the_deadline(self, generate_client):
        """``fetch`` with a real call for a new client on a peer whose ``GenerateClient``
        is ``generate_client``."""
        servicer = type("Peer", (gateway.Gateway,), {"GenerateClient": generate_client})()
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        celaut_pb2_grpc.add_GatewayServicer_to_server(servicer, server)
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, None)
        self.minting.stop()
        for name, value in (("is_peer_available", True),
                            ("peer_channel", grpc.insecure_channel(f"127.0.0.1:{port}"))):
            mock.patch.object(manager, name, return_value=value).start()
        mock.patch.object(manager.sc, "get_peer_client", return_value=None).start()
        mock.patch.object(claim_fetch, "DEADLINE_SECONDS", 1.0).start()
        start = time.monotonic()
        self.assertEqual(claim_fetch.fetch([(bytes(32), SUBSET)]), 0)
        self.assertGreaterEqual(time.monotonic() - start, 0.9)
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual((self.asked, claim_fetch._misses), ([], {}))

    def test_a_digest_that_no_peer_holds_is_not_asked_again(self):
        for peer in PEERS[1:]:
            self.add_peer(peer)
        self.assertEqual(claim_fetch.fetch([(bytes(32), SUBSET)]), 0)
        self.assertEqual(len(self.asked), claim_fetch.PEERS_PER_DIGEST)
        claim_fetch.fetch([(bytes(32), SUBSET)])
        self.assertEqual(len(self.asked), claim_fetch.PEERS_PER_DIGEST)
        with mock.patch.object(claim_fetch.time, "monotonic",
                               return_value=claim_fetch.time.monotonic()
                               + claim_fetch.MISS_SECONDS + 1):
            claim_fetch.fetch([(bytes(32), SUBSET)])
        self.assertEqual(len(self.asked), 2 * claim_fetch.PEERS_PER_DIGEST)

    def test_one_call_asks_for_a_limited_number_of_digests_and_the_next_for_the_rest(self):
        most = claim_fetch.MAX_DIGESTS_PER_REFRESH
        wanted = [(number.to_bytes(32, "big"), SUBSET) for number in range(most + 3)]
        claim_fetch.fetch(wanted)
        self.assertEqual(self.asked, [digest for digest, _ in wanted[:most]])
        claim_fetch.fetch(wanted)
        self.assertEqual(self.asked, [digest for digest, _ in wanted])

    def test_after_the_deadline_it_asks_no_more_and_records_no_miss(self):
        with mock.patch.object(claim_fetch, "DEADLINE_SECONDS", 0):
            claim_fetch.fetch([(bytes(32), SUBSET)])
        self.assertEqual(self.asked, [])
        claim_fetch.fetch([(bytes(32), SUBSET)])
        self.assertEqual(self.asked, [bytes(32)])

    def read_chain(self, boxes, local=None):
        def search(api_url, registers):
            return iter([box for box in boxes
                         if box["additionalRegisters"]["R4"]["renderedValue"] == registers["R4"]])

        with mock.patch.object(ergo_opinions, "_opinion_boxes", side_effect=search), \
                mock.patch.object(ergo_opinions, "_Chain", _Chain), \
                mock.patch.object(ergo_opinions, "explorer_api_url", return_value="x"), \
                mock.patch.object(offchain_proof, "local_formal_ids",
                                  return_value={A} if local is None else local):
            return ergo_opinions.claims_opinions()

    def box(self, digest, type_name=None, **kwargs):
        return proof_box(r4=opinion_types.r4_of(type_name or SUBSET), r5=digest,
                         r6=R6_OBJECT_DIGEST, **kwargs)

    def credit(self, value=1.0):
        self.sql.replace_onchain_opinions("ergo", PEERS[0], [(PROOF, 1.0, ERG, value)])

    def test_the_claim_of_an_unknown_box_is_got_and_has_weight(self):
        digest, data = self.claim()
        self.objects[digest] = data
        self.credit()
        with mock.patch("src.reputation_system.interface._claim_readers",
                        return_value={"ergo": lambda: self.read_chain([self.box(digest)])}):
            self.assertEqual(onchain_indexer.refresh_claims(), 1)
        rows = self.sql.get_onchain_claim_opinions()
        self.assertEqual([row["subject_id"] for row in rows],
                         [onchain_indexer.claim_key(SUBSET, A, B)])
        self.assertGreater(sum(onchain_credit.claim_weights(rows).values()), 0)
        self.assertEqual(self.fetched(), [data])
        # The node holds it now: it does not ask again.
        self.assertEqual(len(self.read_chain([self.box(digest)])), 1)
        self.assertEqual(self.asked, [digest])
        # With no box for the digest, the node deletes it.
        self.assertEqual(self.read_chain([]), [])
        self.assertEqual(self.fetched(), [])

    def test_it_does_not_ask_for_a_claim_that_would_have_no_weight(self):
        digest, data = self.claim()
        self.objects[digest] = data
        self.assertEqual(self.read_chain([self.box(digest)]), [])
        self.credit(0.0)
        self.assertEqual(self.read_chain([self.box(digest)]), [])
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
