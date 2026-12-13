"""Execution receipts (#419): encodings, signatures, chains, and the test vectors.

A receipt is a ``Signed`` StartReceipt, TunnelCheckpoint or ObserveCheckpoint. The
vectors at the top are the parts of a receipt that another implementation must
calculate the same way (the chatui client is in Rust): the execution name, the
canonical text of the environment variables, its digest, and the heads of the chains.
The signature covers the exact bytes of the ``Signed.Body``, which hold the schema
and the bibliography of the contract files, so it is not a fixed vector here.
"""
import hashlib
import os
import unittest

IMPORT_ERROR = None
try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from protos import celaut_pb2
    from protos import observe_pb2
    from protos import registry_pb2
    from src.identity import execution_receipt as er
    from src.identity import signed as signed_mod
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


# --- the vector inputs -----------------------------------------------------------
VECTOR_PRIVATE_KEY = bytes(range(32))           # 000102...1f
VECTOR_TOKEN = "instance-token-for-vectors"
VECTOR_SERVICE_TYPE = hashlib.sha3_256(b"").digest()
VECTOR_SERVICE_VALUE = hashlib.sha3_256(b"service").digest()
VECTOR_ENVS = {"B": b"\xff\x00", "A": b"1"}
VECTOR_SALT = bytes(range(16))
VECTOR_INITIAL_MU = 12345678
VECTOR_RESOURCES = dict(cpu_period=100000, cpu_quota=200000, mem_limit=536870912,
                        disk_space=1073741824)
VECTOR_TS = 1798329600
VECTOR_SESSION = bytes.fromhex("00112233445566778899aabbccddeeff")

# --- the vector outputs ----------------------------------------------------------
VECTOR_PEER_ID = "03a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b8"
VECTOR_EXECUTION_NAME = "b08b762433f9c582f3347fbe192e523260278d24533a94e1972fbcddba42158a"
VECTOR_CANONICAL_ENVS = "client~41~31/client~42~ff00"
VECTOR_ENVS_DIGEST = "e684ff3022c2a14c62addd0129cd4a5d3dc95b2d13a924ce4fc57aa7e9842a45"
VECTOR_IN_HEAD = "4cc36e6c5ce771828a06755610180b0db14686b7b88ec9aca2d94dc67cb82b58"
VECTOR_OUT_HEAD = "721ba2dbda02e1f8d3f9bf151175163f77ece18af91d85a2357a438d36f2ed85"


def _key():
    return ed25519.Ed25519PrivateKey.from_private_bytes(VECTOR_PRIVATE_KEY)


def _signer():
    return er.key_signer(_key())


def _start(**kwargs):
    args = dict(signer=_signer(), peer_id=VECTOR_PEER_ID, ts=VECTOR_TS, salt=VECTOR_SALT,
                resources=registry_pb2.Sysresources(**VECTOR_RESOURCES))
    args.update(kwargs)
    return er.start_receipt(
        VECTOR_TOKEN,
        celaut_pb2.Hash(type=VECTOR_SERVICE_TYPE, value=VECTOR_SERVICE_VALUE),
        VECTOR_ENVS, VECTOR_INITIAL_MU, **args)


def _content(receipt):
    return er.read(receipt).content


def _resign(content):
    """``content`` signed again with the key of the vectors: what a lying node can do."""
    return signed_mod.wrap_with(content, _key())


class _Clock:
    def __init__(self, now: float = 0.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


def _chain(plane=None, coverage=None, **kwargs):
    defaults = dict(
        signer=_signer(), peer_id=VECTOR_PEER_ID, session=VECTOR_SESSION,
        port=8080, clock=lambda: VECTOR_TS, every_bytes=1 << 30, every_seconds=1e9,
    )
    defaults.update(kwargs)
    return er.ReceiptChain(VECTOR_TOKEN, plane or er.PLANE_TUNNEL,
                           coverage or er.COVERAGE_CLIENT_TUNNEL, **defaults)


def _checkpoint():
    chain = _chain()
    chain.record(er.DIRECTION_IN, b"ping")
    chain.record(er.DIRECTION_OUT, b"pong")
    chain.record(er.DIRECTION_OUT, b"!")
    return chain.checkpoint(mu_charged=7)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class VectorTests(unittest.TestCase):
    """Fixed inputs give fixed values: what another implementation must reproduce."""

    def test_the_key_of_the_vectors(self):
        self.assertEqual(er.read(_start().signed).peer_id, VECTOR_PEER_ID)
        self.assertEqual(signed_mod.signer_hex(_start().signed), VECTOR_PEER_ID)

    def test_execution_name_is_blake2b_of_the_token_and_the_raw_key(self):
        expected = hashlib.blake2b(
            VECTOR_TOKEN.encode("utf-8") + bytes.fromhex(VECTOR_PEER_ID), digest_size=32
        ).hexdigest()
        self.assertEqual(er.execution_name(VECTOR_TOKEN, VECTOR_PEER_ID), expected)
        self.assertEqual(expected, VECTOR_EXECUTION_NAME)

    def test_envs(self):
        self.assertEqual(er.canonical_envs(VECTOR_ENVS), VECTOR_CANONICAL_ENVS)
        self.assertEqual(er.envs_digest(VECTOR_ENVS, VECTOR_SALT), VECTOR_ENVS_DIGEST)
        self.assertEqual(
            VECTOR_ENVS_DIGEST,
            hashlib.blake2b(VECTOR_SALT + VECTOR_CANONICAL_ENVS.encode(), digest_size=32).hexdigest(),
        )

    def test_start_receipt(self):
        start = _start()
        self.assertEqual(start.salt, VECTOR_SALT)
        c = _content(start.signed)
        self.assertIsInstance(c, celaut_pb2.StartReceipt)
        self.assertEqual(c.ts, VECTOR_TS)
        self.assertEqual(c.execution_name, er.as_hash(VECTOR_EXECUTION_NAME))
        self.assertEqual(c.envs_digest, er.as_hash(VECTOR_ENVS_DIGEST))
        self.assertEqual(bytes(c.execution_name.type), hashlib.blake2b(b"", digest_size=32).digest())
        self.assertEqual(c.service_id.value, VECTOR_SERVICE_VALUE)
        self.assertEqual(c.initial_mu.n, str(VECTOR_INITIAL_MU))
        self.assertTrue(er.verify(start.signed, peer_id=VECTOR_PEER_ID, token=VECTOR_TOKEN))

    def test_the_salt_is_not_in_the_signed_bytes(self):
        # A fixed salt can by chance be inside a document of the bibliography (the
        # bytes 0 to 15 are in one of them). A random salt makes that impossible.
        salt = os.urandom(16)
        start = _start(salt=salt)
        self.assertEqual(start.salt, salt)
        self.assertNotIn(salt, start.signed.body)

    def test_the_start_names_what_the_node_reserved_by_formal(self):
        from src.utils import descriptor_file, quantities
        signed = _start().signed
        c = _content(signed)
        bibliography = list(celaut_pb2.Signed.Body.FromString(signed.body).bibliography)
        expected = quantities.resource_quantities(registry_pb2.Sysresources(**VECTOR_RESOURCES))
        self.assertEqual(len(c.reserved), len(expected))
        # The references of a quantity index the bibliography of the body. The expected
        # quantities are in catalog form (None). The two are equal by structure.
        for got, want in zip(c.reserved, expected):
            self.assertEqual(got.value, want.value)
            self.assertTrue(descriptor_file.equal(
                got.descriptor, bibliography, want.descriptor, None))
        self.assertTrue(all(len(q.descriptor.formal) for q in c.reserved))

    def test_a_start_on_a_peer_reserves_nothing_here(self):
        c = _content(_start(resources=None).signed)
        self.assertEqual(list(c.reserved), [])
        self.assertTrue(er.verify(_start(resources=None).signed, token=VECTOR_TOKEN))

    def test_checkpoint_receipt(self):
        receipt = _checkpoint()
        c = _content(receipt)
        self.assertIsInstance(c, celaut_pb2.TunnelCheckpoint)
        self.assertEqual((c.port, c.seq, c.close, c.session), (8080, 1, False, VECTOR_SESSION))
        self.assertEqual(c.into_instance, er.event_chain(1, 4, VECTOR_IN_HEAD))
        self.assertEqual(c.from_instance, er.event_chain(2, 5, VECTOR_OUT_HEAD))
        self.assertEqual(c.mu_charged.n, "7")
        self.assertEqual(c.execution_name, er.as_hash(VECTOR_EXECUTION_NAME))
        self.assertTrue(er.verify(receipt, token=VECTOR_TOKEN))

    def test_chain_heads_by_hand(self):
        ping = hashlib.blake2b(b"ping", digest_size=32).hexdigest()
        text = f"{'0' * 64}|1|in|4|{ping}"
        self.assertEqual(hashlib.blake2b(text.encode(), digest_size=32).hexdigest(), VECTOR_IN_HEAD)

    def test_the_digest_of_a_receipt_is_of_its_signed_bytes(self):
        receipt = _checkpoint()
        self.assertEqual(er.receipt_digest(receipt),
                         hashlib.blake2b(receipt.body, digest_size=32).hexdigest())

    def test_the_context_is_the_schema_of_the_content(self):
        from src.identity import schemas
        body = celaut_pb2.Signed.Body.FromString(_checkpoint().body)
        from src.utils import descriptor_file
        bibliography = list(body.bibliography)
        self.assertTrue(schemas.is_schema_of(body.context, "celaut.TunnelCheckpoint", bibliography))
        self.assertTrue(descriptor_file.equal(
            body.scheme, bibliography, signed_mod.signature_scheme(), None))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class EncodingTests(unittest.TestCase):

    def test_the_spelling_of_the_key_does_not_change_the_name(self):
        self.assertEqual(er.execution_name(VECTOR_TOKEN, VECTOR_PEER_ID.upper()),
                         VECTOR_EXECUTION_NAME)

    def test_a_name_needs_a_real_key(self):
        with self.assertRaises(ValueError):
            er.execution_name(VECTOR_TOKEN, "not a key")

    def test_the_digest_reads_raw_bytes_not_decoded_text(self):
        self.assertNotEqual(er.envs_digest({"A": b"\xff"}, VECTOR_SALT),
                            er.envs_digest({"A": b"\xfe"}, VECTOR_SALT))

    def test_salt_and_origin_change_the_digest(self):
        base = er.envs_digest(VECTOR_ENVS, VECTOR_SALT)
        self.assertNotEqual(base, er.envs_digest(VECTOR_ENVS, bytes(16)))
        self.assertNotEqual(base, er.envs_digest(VECTOR_ENVS, VECTOR_SALT, {"A": er.ORIGIN_NODE}))
        with self.assertRaises(ValueError):
            er.envs_digest(VECTOR_ENVS, VECTOR_SALT, {"A": "other"})

    def test_the_order_of_the_map_does_not_matter(self):
        self.assertEqual(er.envs_digest({"A": b"1", "B": b"2"}, VECTOR_SALT),
                         er.envs_digest({"B": b"2", "A": b"1"}, VECTOR_SALT))

    def test_no_envs(self):
        self.assertEqual(er.canonical_envs({}), "")

    def test_descendant_names_have_their_own_prefix(self):
        self.assertNotEqual(er.execution_name_by_ref(VECTOR_TOKEN, VECTOR_PEER_ID),
                            er.execution_name(VECTOR_TOKEN, VECTOR_PEER_ID))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TamperTests(unittest.TestCase):

    def test_each_changed_byte_of_the_body_is_refused(self):
        for receipt in (_start().signed, _checkpoint()):
            for index in (0, len(receipt.body) // 2, len(receipt.body) - 1):
                with self.subTest(index=index):
                    body = bytearray(receipt.body)
                    body[index] ^= 1
                    changed = celaut_pb2.Signed(body=bytes(body), signature=receipt.signature)
                    self.assertTrue(er.problems(changed))

    def test_a_changed_signature_is_refused(self):
        receipt = _checkpoint()
        signature = bytearray(receipt.signature)
        signature[0] ^= 1
        changed = celaut_pb2.Signed(body=receipt.body, signature=bytes(signature))
        self.assertIn("the signature does not verify", er.problems(changed))

    def test_a_changed_salt_no_longer_opens_the_envs(self):
        start = _start()
        self.assertTrue(er.envs_match(start.signed, VECTOR_ENVS, start.salt))
        self.assertFalse(er.envs_match(start.signed, VECTOR_ENVS, bytes(16)))

    def test_a_longer_salt_cannot_open_the_envs_with_fewer_variables(self):
        """Nothing separates the salt from the text: a salt that holds the first entry
        would open the digest with fewer variables. The length check refuses it."""
        envs = {"A": b"1", "B": b"2"}
        start = _start()
        salt = start.salt
        c = _content(start.signed)
        c.envs_digest.CopyFrom(er.as_hash(er.envs_digest(envs, salt)))
        forged = _resign(c)
        longer = salt + b"client~41~31/"
        self.assertTrue(er.envs_match(forged, envs, salt))
        self.assertFalse(er.envs_match(forged, {"B": b"2"}, longer))

    def test_envs_match_needs_the_right_map_and_a_start(self):
        start = _start()
        self.assertFalse(er.envs_match(start.signed, {"A": b"1"}, start.salt))
        self.assertFalse(er.envs_match(_checkpoint(), VECTOR_ENVS, VECTOR_SALT))

    def test_the_wrong_token_or_node(self):
        receipt = _start().signed
        self.assertTrue(er.problems(receipt, token="another token"))
        other = ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))
        other_id = signed_mod.public_bytes(other).hex()
        self.assertIn("the signer is not the expected node", er.problems(receipt, peer_id=other_id))

    def test_a_receipt_signed_by_another_key(self):
        other = ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))
        receipt = _start().signed
        body = celaut_pb2.Signed.Body.FromString(receipt.body)
        forged = celaut_pb2.Signed(body=receipt.body, signature=other.sign(receipt.body))
        self.assertIn("the signature does not verify", er.problems(forged))
        self.assertEqual(body.signer.hex(), VECTOR_PEER_ID)

    def test_a_scheme_this_code_does_not_verify(self):
        receipt = _start().signed
        body = celaut_pb2.Signed.Body.FromString(receipt.body)
        del body.scheme.formal[:]
        body.scheme.formal.add().text = b"class=signature-scheme\nname=other\n"
        data = body.SerializeToString()
        self.assertIn("the signature does not verify",
                      er.problems(celaut_pb2.Signed(body=data, signature=_key().sign(data))))

    def test_another_message_is_not_a_receipt(self):
        signed = signed_mod.wrap_with(celaut_pb2.Amount(n="1"), _key())
        self.assertIsNone(er.read(signed))
        self.assertTrue(er.problems(signed))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ShapeTests(unittest.TestCase):

    def test_the_valid_shapes(self):
        self.assertEqual(er.problems(_start().signed, token=VECTOR_TOKEN), [])
        self.assertEqual(er.problems(_checkpoint(), token=VECTOR_TOKEN), [])
        observe = _chain(er.PLANE_OBSERVE, er.COVERAGE_TAP, capture_mode="pcap")
        self.assertEqual(er.problems(observe.checkpoint(), token=VECTOR_TOKEN), [])

    def test_a_start_receipt_with_no_service(self):
        c = _content(_start().signed)
        c.ClearField("service_id")
        self.assertIn("a start receipt needs service_id", er.problems(_resign(c)))

    def test_a_hash_of_another_type(self):
        c = _content(_start().signed)
        c.envs_digest.type = hashlib.sha256(b"").digest()
        self.assertIn("envs_digest is not a Blake2b-256 hash", er.problems(_resign(c)))

    def test_a_tunnel_checkpoint_needs_port_and_charge(self):
        c = _content(_checkpoint())
        c.port = 0
        c.mu_charged.n = ""
        found = er.problems(_resign(c))
        self.assertIn("a tunnel checkpoint needs its port", found)
        self.assertIn("mu_charged is not a decimal amount of 0 or more", found)

    def test_a_checkpoint_needs_session_and_seq(self):
        c = _content(_checkpoint())
        c.session = b"\x01"
        c.seq = 0
        found = er.problems(_resign(c))
        self.assertIn("session is not 16 bytes", found)
        self.assertIn("seq is not 1 or more", found)

    def test_an_observe_checkpoint_of_the_wrong_coverage(self):
        chain = _chain(er.PLANE_OBSERVE, er.COVERAGE_CLIENT_TUNNEL, capture_mode="pcap")
        self.assertTrue(any("coverage" in p for p in er.problems(chain.checkpoint())))

    def test_an_instance_tap_needs_pcap(self):
        chain = _chain(er.PLANE_OBSERVE, er.COVERAGE_TAP, capture_mode="conntrack")
        self.assertIn("coverage instance-tap needs capture_mode pcap",
                      er.problems(chain.checkpoint()))

    def test_an_observe_checkpoint_needs_capture_mode(self):
        chain = _chain(er.PLANE_OBSERVE, er.COVERAGE_COUNTERS)
        self.assertIn("an observe checkpoint needs capture_mode", er.problems(chain.checkpoint()))

    def test_an_observe_checkpoint_is_its_own_message(self):
        receipt = _chain(er.PLANE_OBSERVE, er.COVERAGE_COUNTERS,
                         capture_mode="conntrack", degraded_reason="no pcap").checkpoint()
        c = _content(receipt)
        self.assertIsInstance(c, observe_pb2.ObserveCheckpoint)
        self.assertEqual((c.coverage, c.capture_mode, c.degraded_reason),
                         (er.COVERAGE_COUNTERS, "conntrack", "no pcap"))
        self.assertEqual(er.read(receipt).plane, er.PLANE_OBSERVE)

    def test_an_unknown_plane_is_refused(self):
        with self.assertRaises(ValueError):
            _chain("other")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ChainTests(unittest.TestCase):

    def test_a_client_rebuilds_each_chain_from_its_own_messages(self):
        chain = _chain()
        sent, got = [b"a", b"bb", b"ccc"], [b"x" * 70000, b"y"]
        chain.record(er.DIRECTION_OUT, got[0])
        for message in sent:
            chain.record(er.DIRECTION_IN, message)
        chain.record(er.DIRECTION_OUT, got[1])
        r = er.read(chain.checkpoint())
        self.assertEqual(er.replay_chain(sent, er.DIRECTION_IN),
                         (r.in_events, r.in_bytes, r.in_head))
        self.assertEqual(er.replay_chain(got, er.DIRECTION_OUT),
                         (r.out_events, r.out_bytes, r.out_head))

    def test_dropping_reordering_or_adding_an_event_changes_the_head(self):
        events = [b"1", b"2", b"3"]
        head = er.replay_chain(events, er.DIRECTION_IN)[2]
        for changed in ([b"1", b"3"], [b"2", b"1", b"3"], [b"1", b"2", b"3", b"4"],
                        [b"1", b"2", b"4"]):
            self.assertNotEqual(er.replay_chain(changed, er.DIRECTION_IN)[2], head)
        self.assertNotEqual(er.replay_chain(events, er.DIRECTION_OUT)[2], head)

    def test_a_length_apart_from_the_payload(self):
        count, total, _ = er.replay_chain([(1500, b"")], er.DIRECTION_IN)
        self.assertEqual((count, total), (1, 1500))

    def test_no_event_is_the_genesis(self):
        r = er.read(_chain().checkpoint())
        self.assertEqual((r.in_head, r.out_head), (er.CHAIN_GENESIS, er.CHAIN_GENESIS))

    def test_checkpoints_are_numbered_and_cumulative(self):
        chain = _chain()
        receipts = []
        for n in range(3):
            chain.record(er.DIRECTION_IN, b"m" * (n + 1))
            receipts.append(chain.checkpoint(mu_charged=n))
        receipts.append(chain.checkpoint(mu_charged=9, final=True))
        views = [er.read(r) for r in receipts]
        self.assertEqual([r.seq for r in views], [1, 2, 3, 4])
        self.assertEqual([r.in_events for r in views], [1, 2, 3, 3])
        self.assertEqual([r.in_bytes for r in views], [1, 3, 6, 6])
        self.assertEqual([r.kind for r in views], ["checkpoint"] * 3 + ["close"])
        self.assertEqual(len({r.session for r in views}), 1)
        self.assertTrue(er.check_sequence(receipts, token=VECTOR_TOKEN)["valid"])

    def test_nothing_after_the_close(self):
        chain = _chain()
        chain.record(er.DIRECTION_IN, b"m")
        self.assertIsNotNone(chain.checkpoint(final=True))
        chain.record(er.DIRECTION_IN, b"late")
        self.assertIsNone(chain.checkpoint())
        self.assertIsNone(chain.checkpoint(final=True))
        self.assertFalse(chain.due())

    def test_due_by_bytes_or_by_time_and_only_after_traffic(self):
        clock = _Clock(100.0)
        chain = _chain(every_bytes=10, every_seconds=5, monotonic=clock)
        self.assertFalse(chain.due())
        clock.now += 60
        self.assertFalse(chain.due())       # idle: no checkpoint
        chain.record(er.DIRECTION_IN, b"123")
        self.assertTrue(chain.due())        # time passed, and there is traffic
        chain.checkpoint()
        chain.record(er.DIRECTION_IN, b"123")
        self.assertFalse(chain.due())
        chain.record(er.DIRECTION_OUT, b"1234567")
        self.assertTrue(chain.due())        # 10 bytes since the last one

    def test_a_signer_that_fails_changes_nothing(self):
        """Sign first, then change the state (#593 review): a failed signature does not
        use the seq and does not close the chain, and it does not raise."""
        clock = _Clock(100.0)
        calls = []
        sign = _signer()

        def flaky(content):
            calls.append(content.seq)
            if len(calls) == 1:
                raise RuntimeError("no key")
            if len(calls) == 2:
                return None
            return sign(content)

        chain = _chain(signer=flaky, every_bytes=1, every_seconds=5, monotonic=clock)
        chain.record(er.DIRECTION_IN, b"ab")
        self.assertTrue(chain.due())
        self.assertIsNone(chain.checkpoint(mu_charged=1))
        self.assertFalse(chain.due())             # waits one every_seconds to try again
        clock.now += 5
        self.assertTrue(chain.due())
        self.assertIsNone(chain.checkpoint(mu_charged=1, final=True))   # close fails too
        chain.record(er.DIRECTION_IN, b"cd")      # the chain is still open
        close = chain.checkpoint(mu_charged=2, final=True)
        self.assertEqual(calls, [1, 1, 1])        # the failed tries did not use the seq
        r = er.read(close)
        self.assertEqual((r.kind, r.seq, r.in_events), (er.KIND_CLOSE, 1, 2))
        self.assertTrue(er.verify(close, token=VECTOR_TOKEN))
        self.assertIsNone(chain.checkpoint())

    def test_two_streams_have_two_sessions(self):
        self.assertNotEqual(
            er.ReceiptChain(VECTOR_TOKEN, er.PLANE_TUNNEL, er.COVERAGE_CLIENT_TUNNEL,
                            signer=_signer(), peer_id=VECTOR_PEER_ID).session,
            er.ReceiptChain(VECTOR_TOKEN, er.PLANE_TUNNEL, er.COVERAGE_CLIENT_TUNNEL,
                            signer=_signer(), peer_id=VECTOR_PEER_ID).session,
        )

    def test_a_descendant_stream_is_named_by_its_instance_ref(self):
        chain = _chain(instance_ref="ab" * 32)
        r = er.read(chain.checkpoint())
        self.assertEqual(r.execution_name, er.execution_name_by_ref("ab" * 32, VECTOR_PEER_ID))
        self.assertEqual(er.problems(chain.checkpoint(final=True), instance_ref="ab" * 32), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SequenceTests(unittest.TestCase):

    def _stream(self, n=3, close=True):
        chain = _chain(session=None)
        out = []
        for i in range(n):
            chain.record(er.DIRECTION_IN, b"m")
            out.append(chain.checkpoint(mu_charged=i))
        if close:
            out.append(chain.checkpoint(mu_charged=n, final=True))
        return out

    def test_a_valid_set(self):
        report = er.check_sequence([_start().signed] + self._stream(), token=VECTOR_TOKEN)
        self.assertTrue(report["valid"], report)
        stream = next(iter(report["streams"].values()))
        self.assertTrue(stream["closed"])
        self.assertEqual(stream["last_seq"], 4)
        self.assertEqual(stream["port"], 8080)

    def test_two_signed_receipts_for_one_seq_are_a_contradiction(self):
        stream = self._stream(close=False)
        forged = _content(stream[1])
        forged.into_instance.bytes += 100
        forged.into_instance.events += 1
        report = er.check_sequence(stream + [_resign(forged)])  # the same key signs both
        self.assertEqual(len(report["contradictions"]), 1)
        self.assertFalse(report["valid"])

    def test_two_start_receipts_for_one_name(self):
        a = _start().signed
        b = _content(a)
        b.initial_mu.n = "1"
        self.assertEqual(len(er.check_sequence([a, _resign(b)])["contradictions"]), 1)

    def test_a_counter_that_goes_down(self):
        stream = self._stream(close=False)
        c = _content(stream[2])
        c.into_instance.bytes = 0
        stream[2] = _resign(c)
        report = er.check_sequence(stream)
        self.assertTrue(any("goes down" in e for e in report["errors"]))

    def test_the_charge_goes_down(self):
        stream = self._stream(close=False)
        c = _content(stream[2])
        c.mu_charged.n = "0"
        c2 = _content(stream[1])
        c2.mu_charged.n = "5"
        report = er.check_sequence([stream[0], _resign(c2), _resign(c)])
        self.assertTrue(any("charge goes down" in e for e in report["errors"]))

    def test_a_checkpoint_after_the_close(self):
        stream = self._stream()
        late = _content(stream[-1])
        late.close, late.seq = False, late.seq + 1
        report = er.check_sequence(stream + [_resign(late)])
        self.assertTrue(any("after its close" in e for e in report["errors"]))

    def test_a_gap_is_reported_but_is_not_an_error(self):
        stream = self._stream()
        report = er.check_sequence([stream[0], stream[2], stream[3]])
        self.assertEqual(report["gaps"], [{"session": er.read(stream[0]).session,
                                           "from": 2, "to": 2}])
        self.assertTrue(report["valid"])

    def test_a_tampered_receipt_in_the_set(self):
        stream = self._stream()
        stream[1] = celaut_pb2.Signed(body=stream[1].body + b"\x00", signature=stream[1].signature)
        report = er.check_sequence(stream)
        self.assertFalse(report["valid"])
        self.assertFalse(report["receipts"][1]["valid"])

    def test_receipts_of_two_executions(self):
        other = er.start_receipt("another", celaut_pb2.Hash(type=b"t", value=b"v"), {}, 1,
                                 signer=_signer(), peer_id=VECTOR_PEER_ID)
        report = er.check_sequence([_start().signed, other.signed])
        self.assertIn("the receipts name more than one execution", report["errors"])

    def test_an_empty_set_is_not_valid(self):
        self.assertFalse(er.check_sequence([])["valid"])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class JsonTests(unittest.TestCase):

    def test_a_receipt_goes_through_json_with_the_same_bytes(self):
        receipt = _checkpoint()
        again = er.from_json_dict(er.to_json_dict(receipt))
        self.assertEqual(again, receipt)
        self.assertTrue(er.verify(again, token=VECTOR_TOKEN))

    def test_the_content_for_a_reader(self):
        view = er.content_json(_start().signed)
        self.assertEqual(view["type"], "celaut.StartReceipt")
        self.assertEqual(view["signer"], VECTOR_PEER_ID)


if __name__ == "__main__":
    unittest.main()
