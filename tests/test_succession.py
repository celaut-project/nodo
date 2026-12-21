"""The succession of an identity (#730): two keys state that one identity is replaced by another.

Covers the check of the two signatures, the table, what a node takes and gives, the two RPCs of
``celaut.succession.Successions`` on a real gRPC server, and the layer that announces them.
"""
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
from concurrent import futures
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    import grpc
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from protos import celaut_pb2 as celaut
    from protos import succession_pb2, succession_pb2_grpc, succession_bee
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.identity import schemes, signed, succession as succession_mod
    from src.identity import transport_stack
    from src.reputation_system import offchain_limits, successions
    from src.utils.bee_client import BeeClient
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

skip_if_missing = unittest.skipIf(IMPORT_ERROR is not None,
                                  f"Missing runtime dependencies: {IMPORT_ERROR}")


def _ed():
    return ed25519.Ed25519PrivateKey.generate()


def _hex(private_key) -> str:
    return signed.public_bytes(private_key).hex()


def _flip(envelope):
    sig = bytearray(envelope.signature)
    sig[0] ^= 1
    envelope.signature = bytes(sig)


@skip_if_missing
class CheckTests(unittest.TestCase):
    """The two keys and the statement."""

    @classmethod
    def setUpClass(cls):
        cls.old, cls.new = _ed(), _ed()
        cls.good = succession_mod.make(cls.old, cls.new, sequence=3, not_before=7)

    def _copy(self):
        copy = succession_pb2.Succession()
        copy.CopyFrom(self.good)
        return copy

    def test_a_succession_signed_by_both_keys_verifies(self):
        opened, why = succession_mod.check(self.good)
        self.assertIsNone(why)
        self.assertEqual(
            opened, succession_mod.Opened(_hex(self.old), _hex(self.new), 3, 7))

    def test_a_bad_signature_of_the_old_key_fails(self):
        bad = self._copy()
        _flip(bad.by_old)
        self.assertEqual(succession_mod.check(bad),
                         (None, "the signature of the old key is not valid"))

    def test_a_bad_signature_of_the_new_key_fails(self):
        bad = self._copy()
        _flip(bad.by_new)
        self.assertEqual(succession_mod.check(bad),
                         (None, "the signature of the new key is not valid"))

    def test_one_signature_is_not_enough(self):
        only_old = succession_pb2.Succession(by_old=self.good.by_old)
        only_new = succession_pb2.Succession(by_new=self.good.by_new)
        self.assertEqual(succession_mod.check(only_old)[1], "no signature of the new key")
        self.assertEqual(succession_mod.check(only_new)[1], "no signature of the old key")

    def test_the_two_signatures_in_the_wrong_places_fail(self):
        swapped = succession_pb2.Succession(by_old=self.good.by_new, by_new=self.good.by_old)
        self.assertEqual(succession_mod.check(swapped)[1],
                         "the signer of the first signature is not the old key")

    def test_two_different_statements_are_not_a_succession(self):
        other = succession_mod.make(self.old, self.new, sequence=4, not_before=7)
        mixed = succession_pb2.Succession(by_old=self.good.by_old, by_new=other.by_new)
        self.assertEqual(succession_mod.check(mixed)[1],
                         "the two keys did not sign the same statement")

    def test_a_third_key_cannot_take_the_place_of_the_new_one(self):
        # The old key names a successor, and a stranger signs the other half.
        stranger = _ed()
        content = succession_mod.statement(
            signed.public_bytes(self.old), signed.public_bytes(self.new), 1, 0)
        forged = succession_pb2.Succession(
            by_old=signed.wrap_with(content, self.old),
            by_new=signed.wrap_with(content, stranger))
        self.assertEqual(succession_mod.check(forged)[1],
                         "the signer of the second signature is not the new key")

    def test_a_key_cannot_succeed_itself(self):
        with self.assertRaises(ValueError):
            succession_mod.make(self.old, self.old)

    def test_the_content_of_another_type_is_not_a_statement(self):
        other = signed.wrap_with(celaut.Client(client_id="x"), self.old)
        wrong = succession_pb2.Succession(by_old=other, by_new=self.good.by_new)
        self.assertEqual(succession_mod.check(wrong)[1],
                         "the signature of the old key is not valid")

    def test_the_size_is_checked_before_any_signature(self):
        with patch.object(signed, "open_signed") as opened:
            self.assertEqual(succession_mod.check(self.good, max_bytes=10),
                             (None, "over the size that this node accepts"))
        opened.assert_not_called()

    def test_it_is_not_a_succession(self):
        self.assertEqual(succession_mod.check(None)[1], "not a succession")

    @unittest.skipIf(schemes.SCHEMES.get(schemes.ML_DSA_87) is None, "no ML-DSA in cryptography")
    def test_a_node_can_change_its_scheme(self):
        from cryptography.hazmat.primitives.asymmetric import mldsa
        new = mldsa.MLDSA87PrivateKey.generate()
        opened, why = succession_mod.check(succession_mod.make(self.old, new))
        self.assertIsNone(why)
        self.assertEqual(succession_mod.scheme_ids(opened), ("ed25519", "ml-dsa-87"))


class _Database(unittest.TestCase):
    """An in-memory database with the real schema."""

    def setUp(self):
        self.sc = SQLConnection()
        self._original = SQLConnection._connection
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        SQLConnection._connection = connection
        successions.reset_limits()
        self.addCleanup(self._restore)

    def _restore(self):
        SQLConnection._connection.close()
        SQLConnection._connection = self._original

    def add_peer(self, peer_id: str):
        SQLConnection._connection.execute("INSERT INTO peer (id) VALUES (?)", (peer_id,))
        SQLConnection._connection.commit()


@skip_if_missing
class TableTests(_Database):
    def put(self, old="a", new="b", sequence=1, not_before=0, seen_at=100):
        return self.sc.put_succession(old, new, sequence, not_before, b"o", b"n", seen_at)

    def test_the_first_succession_of_an_identity_is_kept(self):
        self.assertEqual(self.put(), "new")
        row = self.sc.get_succession("a")
        self.assertEqual((row["new_id"], row["sequence"], row["seen_at"]), ("b", 1, 100))
        self.assertIsNone(row["superseded_by"])

    def test_a_higher_sequence_replaces_it_and_the_first_sight_stays(self):
        self.put()
        self.assertEqual(self.put(sequence=2, not_before=9, seen_at=500), "updated")
        row = self.sc.get_succession("a")
        self.assertEqual((row["sequence"], row["not_before"], row["seen_at"]), (2, 9, 100))

    def test_the_same_or_a_lower_sequence_changes_nothing(self):
        self.put(sequence=2)
        self.assertEqual(self.put(sequence=2), "same")
        self.assertEqual(self.put(sequence=1), "same")
        self.assertEqual(self.sc.get_succession("a")["sequence"], 2)

    def test_another_successor_is_a_conflict_and_the_first_stays(self):
        self.put()
        self.assertEqual(self.put(new="c", sequence=9), "conflict")
        self.assertEqual(self.sc.get_succession("a")["new_id"], "b")

    def test_count_list_and_delete(self):
        self.put("a", "b", seen_at=2)
        self.put("c", "d", seen_at=1)
        self.assertEqual(self.sc.count_successions(), 2)
        self.assertEqual([r["old_id"] for r in self.sc.get_successions()], ["c", "a"])
        self.assertTrue(self.sc.delete_succession("a"))
        self.assertIsNone(self.sc.get_succession("a"))


@skip_if_missing
class ReceiveTests(_Database):
    def setUp(self):
        super().setUp()
        self.old, self.new = _ed(), _ed()
        self.good = succession_mod.make(self.old, self.new)

    def test_it_takes_a_succession_of_an_identity_that_it_knows(self):
        self.add_peer(_hex(self.old))
        self.assertIsNone(successions.receive(self.good))
        self.assertEqual(self.sc.get_succession(_hex(self.old))["new_id"], _hex(self.new))

    def test_it_takes_one_whose_new_identity_it_knows(self):
        self.add_peer(_hex(self.new))
        self.assertIsNone(successions.receive(self.good))

    def test_it_does_not_keep_a_succession_that_is_about_nobody_it_knows(self):
        self.assertEqual(successions.receive(self.good),
                         "neither identity is a peer of this node")
        self.assertEqual(self.sc.count_successions(), 0)

    def test_it_keeps_everything_if_the_operator_says_so(self):
        with patch.object(successions.env_manager, "get",
                          side_effect=lambda key, default=None:
                          False if key == "reputation.SUCCESSION_ONLY_KNOWN" else default):
            self.assertIsNone(successions.receive(self.good))

    def test_a_bad_signature_is_refused_and_nothing_is_kept(self):
        self.add_peer(_hex(self.old))
        bad = succession_pb2.Succession()
        bad.CopyFrom(self.good)
        _flip(bad.by_new)
        self.assertEqual(successions.receive(bad), "the signature of the new key is not valid")
        self.assertEqual(self.sc.count_successions(), 0)

    def test_a_second_successor_for_the_same_identity_is_refused(self):
        self.add_peer(_hex(self.old))
        self.assertIsNone(successions.receive(self.good))
        other = succession_mod.make(self.old, _ed(), sequence=5)
        self.assertEqual(successions.receive(other),
                         "this node holds another succession of that identity")
        self.assertEqual(self.sc.get_succession(_hex(self.old))["new_id"], _hex(self.new))

    def test_taking_it_twice_changes_nothing(self):
        self.add_peer(_hex(self.old))
        self.assertIsNone(successions.receive(self.good))
        self.assertIsNone(successions.receive(self.good))
        self.assertEqual(self.sc.count_successions(), 1)

    def test_it_holds_no_more_than_it_keeps(self):
        self.add_peer(_hex(self.old))
        with patch.object(successions, "setting", side_effect=lambda key: {
                "SUCCESSION_ONLY_KNOWN": True, "MAX_STORED_SUCCESSIONS": 0,
                "MAX_SUCCESSION_BYTES": 10 ** 9}[key]):
            self.assertEqual(successions.receive(self.good),
                             "this node holds all the successions that it keeps")

    def test_a_succession_over_its_size_is_refused(self):
        with patch.object(successions, "max_bytes", return_value=100):
            self.assertEqual(successions.receive(self.good),
                             "over the size that this node accepts")


@skip_if_missing
class ServeTests(_Database):
    def setUp(self):
        super().setUp()
        self.made = []
        for _ in range(3):
            old, new = _ed(), _ed()
            self.add_peer(_hex(old))
            made = succession_mod.make(old, new)
            self.assertIsNone(successions.receive(made))
            self.made.append(made)

    def test_it_gives_what_it_holds_as_the_signers_signed_it(self):
        given = list(successions.serve())
        self.assertEqual(len(given), 3)
        sent = {(s.by_old.SerializeToString(), s.by_new.SerializeToString()) for s in self.made}
        self.assertEqual({(s.by_old.SerializeToString(), s.by_new.SerializeToString())
                          for s in given}, sent)
        for succession in given:
            self.assertIsNone(succession_mod.check(succession)[1])

    def test_it_gives_no_more_than_the_limit_of_a_response(self):
        with patch.object(successions, "setting", side_effect=lambda key: {
                "SHARE_SUCCESSIONS": True, "MAX_SUCCESSIONS_PER_RESPONSE": 2}[key]):
            self.assertEqual(len(list(successions.serve())), 2)

    def test_it_gives_no_more_than_the_bytes_that_it_is_given(self):
        one = self.made[0].ByteSize()
        self.assertEqual(len(list(successions.serve(max_total_bytes=one + 1))), 1)
        self.assertEqual(list(successions.serve(max_total_bytes=1)), [])

    def test_it_gives_nothing_if_it_does_not_share(self):
        with patch.object(successions, "setting", side_effect=lambda key: {
                "SHARE_SUCCESSIONS": False}[key]):
            self.assertEqual(list(successions.serve()), [])


@skip_if_missing
class LimitsTests(unittest.TestCase):
    def setUp(self):
        successions.reset_limits()

    def test_a_client_that_pulls_too_often_is_refused(self):
        calls = offchain_limits.setting("PULL_CALLS_PER_CLIENT_PER_HOUR")
        for _ in range(calls):
            successions.admit_pull("c")
        with self.assertRaises(offchain_limits.Refused):
            successions.admit_pull("c")

    def test_the_bytes_of_a_pull_are_counted(self):
        left = successions.admit_pull("c")
        successions.charge_pull("c", left)
        with self.assertRaises(offchain_limits.Refused):
            successions.admit_pull("c")

    def test_a_client_that_is_not_a_peer_may_push(self):
        self.assertGreater(successions.admit_push("stranger"), 0)

    def test_a_node_may_refuse_every_push(self):
        with patch.object(successions, "setting", side_effect=lambda key: {
                "ACCEPT_SUCCESSION_PUSH": False}[key]):
            with self.assertRaises(offchain_limits.Refused):
                successions.admit_push("c")


@skip_if_missing
class RpcTests(_Database):
    """The two RPCs on a real gRPC server, with the bee-rpc objects of the table."""

    def setUp(self):
        super().setUp()
        from src.gateway import extension_services
        from src.gateway.iterables import succession_iterables
        # bee-rpc writes its blocks in these folders. Another test module may have set them to a
        # folder that it removed afterwards, so this class makes its own.
        from bee_rpc.utils import Enviroment, modify_env
        saved = (Enviroment.cache_dir, Enviroment.block_dir, Enviroment.block_depth)
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        # The cleanups run last to first: the folders go back before they are removed, so no
        # later test is left with a folder that does not exist.
        self.addCleanup(lambda: (setattr(Enviroment, "cache_dir", saved[0]),
                                 setattr(Enviroment, "block_dir", saved[1]),
                                 setattr(Enviroment, "block_depth", saved[2])))
        for name in ("cache", "blocks"):
            os.makedirs(os.path.join(root, name))
        modify_env(cache_dir=os.path.join(root, "cache") + "/",
                   block_dir=os.path.join(root, "blocks") + "/", block_depth=10)
        patcher = patch.object(succession_iterables, "require_caller",
                               side_effect=lambda context, client_id: client_id or "anonymous")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        succession_pb2_grpc.add_SuccessionsServicer_to_server(
            extension_services.SuccessionsService(), self.server)
        port = self.server.add_insecure_port("127.0.0.1:0")
        self.server.start()
        self.channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.addCleanup(lambda: (self.channel.close(), self.server.stop(None)))
        self.old, self.new = _ed(), _ed()
        self.good = succession_mod.make(self.old, self.new)

    def test_a_pushed_succession_is_kept_and_then_given(self):
        self.add_peer(_hex(self.old))
        ack = BeeClient.push_succession(self.channel, self.good, client_id="c1", timeout=60)
        self.assertTrue(ack.accepted, ack.reason)
        got = list(BeeClient.get_successions(self.channel, client_id="c2", timeout=60))
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].by_old.SerializeToString(), self.good.by_old.SerializeToString())
        self.assertEqual(got[0].by_new.SerializeToString(), self.good.by_new.SerializeToString())

    def _counting_channel(self):
        """A channel that adds up the bytes that cross it in each direction."""
        counts = {"sent": 0, "received": 0}

        class Count(grpc.StreamStreamClientInterceptor):
            def intercept_stream_stream(self, continuation, details, request_iterator):
                def counted():
                    for message in request_iterator:
                        counts["sent"] += message.ByteSize()
                        yield message

                def received(responses):
                    for message in responses:
                        counts["received"] += message.ByteSize()
                        yield message
                return received(continuation(details, counted()))

        return grpc.intercept_channel(self.channel, Count()), counts

    def test_the_documents_of_a_scheme_are_not_pushed_again(self):
        # Each Signed holds the documents of its scheme, most of its bytes. They go as blocks,
        # and the node says which blocks it holds. Here the client and the node are in one
        # process and share one folder of blocks, so the node holds them from the start:
        # what crosses is a small part of the succession. As one object, all of it crossed.
        self.add_peer(_hex(self.old))
        whole = self.good.ByteSize()
        channel, counts = self._counting_channel()
        ack = BeeClient.push_succession(channel, self.good, client_id="c1", timeout=60)
        self.assertTrue(ack.accepted, ack.reason)
        self.assertGreater(whole, 300_000)
        self.assertLess(counts["sent"], whole / 4,
                        f"{counts['sent']} bytes crossed for a succession of {whole} bytes")

    def test_the_documents_of_a_scheme_are_not_pulled_again(self):
        opened = succession_mod.check(self.good)[0]
        self.sc.put_succession(opened.old_id, opened.new_id, opened.sequence, opened.not_before,
                               self.good.by_old.SerializeToString(),
                               self.good.by_new.SerializeToString())
        channel, counts = self._counting_channel()
        got = list(BeeClient.get_successions(channel, client_id="c1", timeout=60))
        self.assertEqual(len(got), 1)
        whole = self.good.ByteSize()
        self.assertLess(counts["received"], whole / 4,
                        f"{counts['received']} bytes crossed for a succession of {whole} bytes")

    def test_a_succession_with_one_signed_is_answered_at_once_with_the_reason(self):
        # The sender keeps the request open (block_skip). The node does not wait for more.
        self.add_peer(_hex(self.old))
        half = succession_pb2.Succession(by_old=self.good.by_old)
        started = time.time()
        ack = BeeClient.push_succession(self.channel, half, client_id="c1", timeout=60)
        self.assertLess(time.time() - started, 20)
        self.assertFalse(ack.accepted)
        self.assertEqual(ack.reason, "no signature of the new key")
        self.assertEqual(self.sc.count_successions(), 0)

    def test_a_forged_succession_is_answered_with_the_reason(self):
        self.add_peer(_hex(self.old))
        bad = succession_pb2.Succession()
        bad.CopyFrom(self.good)
        _flip(bad.by_old)
        ack = BeeClient.push_succession(self.channel, bad, client_id="c1", timeout=60)
        self.assertFalse(ack.accepted)
        self.assertEqual(ack.reason, "the signature of the old key is not valid")
        self.assertEqual(self.sc.count_successions(), 0)

    def test_a_node_that_does_not_accept_pushes_says_so(self):
        with patch.object(successions, "setting", side_effect=lambda key: {
                "ACCEPT_SUCCESSION_PUSH": False}[key]):
            ack = BeeClient.push_succession(self.channel, self.good, client_id="c1", timeout=60)
        self.assertFalse(ack.accepted)
        self.assertEqual(ack.reason, "This node does not accept pushed successions.")

    def test_a_node_that_holds_none_gives_an_empty_stream(self):
        self.assertEqual(list(BeeClient.get_successions(self.channel, client_id="c", timeout=60)), [])


@skip_if_missing
class LayerTests(unittest.TestCase):
    def test_push_reads_the_succession_as_a_dir_and_the_client_as_a_message(self):
        self.assertEqual(set(succession_bee.Push_input_message_mode),
                         set(succession_bee.SUCCESSION_RPCS["Push"].input))
        self.assertEqual(succession_bee.Push_input_message_mode, {1: False, 2: True})

    def test_the_table_has_the_rpcs_of_the_service(self):
        served = {m.name for m in
                  succession_pb2.DESCRIPTOR.services_by_name["Successions"].methods}
        self.assertEqual(served, set(succession_bee.SUCCESSION_RPCS))

    def test_the_layer_file_is_current(self):
        from contract.scripts import gateway
        spec = next(s for s in gateway.LAYERS if s.tag == "celaut-succession")
        with open(spec.path, "rb") as f:
            self.assertEqual(f.read(), gateway.build(spec),
                             "run: python -m contract.scripts.gateway")

    def test_the_layer_is_above_bee_rpc_after_the_gateway(self):
        tree = transport_stack._layer_tree("tcp", prose=False)
        layer = tree
        while "bee-rpc" not in layer.protocol.tags:
            layer = next(l for l in layer.above if "grpc" in l.protocol.tags or "tls" in l.protocol.tags
                         or "http2" in l.protocol.tags or "bee-rpc" in l.protocol.tags)
        self.assertEqual([l.protocol.tags[0] for l in layer.above],
                         ["celaut-gateway", "celaut-succession"])


if __name__ == "__main__":
    unittest.main()
