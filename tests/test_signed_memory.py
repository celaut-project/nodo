"""Signing and mining with a large body: the same bytes as before, with less memory.

The old forms of ``signed.verify`` and ``offchain_proof.mine`` are in this module. The
tests of the two functions compare the node with them.
"""
import hashlib
import os
import unittest
from unittest.mock import patch

from tests.own_process import in_own_process

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from protos import celaut_pb2 as celaut
    from src.identity import node_identity, schemas, signed
    from src.identity.node_identity import normalize_public_key_hex
    from src.reputation_system import fault_proofs, offchain_proof
    from src.utils import terms
    from src.utils.cost_functions import signed_offer
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MB = 1024 * 1024


def _key():
    return ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


def _old_verify(message):
    """``signed.verify`` as it was."""
    if not message.body or not message.signature:
        return False
    try:
        body = celaut.Signed.Body.FromString(message.body)
    except Exception:
        return False
    if not body.signer:
        return False
    scheme = signed.scheme_of(body.scheme, body.bibliography)
    if scheme is None:
        return False
    public_key_hex = body.signer.hex()
    if normalize_public_key_hex(public_key_hex) != public_key_hex:
        return False
    return scheme.verify(bytes(body.signer), bytes(message.signature), bytes(message.body))


def _old_mine(body, proof, bits, start=0):
    """``offchain_proof.mine`` as it was, with no stop."""
    nonce = int(start)
    while True:
        proof.pow_nonce = nonce
        body.content = proof.SerializeToString()
        raw = body.SerializeToString()
        if offchain_proof.zero_bits(hashlib.blake2b(raw, digest_size=32).digest()) >= bits:
            return raw
        nonce += 1


def _rss():
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class VerifyTests(unittest.TestCase):

    def _cases(self):
        good = signed.wrap_with(celaut.Client(client_id="one"), _key())
        body = celaut.Signed.Body.FromString(good.body)

        def resign(**change):
            other = celaut.Signed.Body()
            other.CopyFrom(body)
            for name, value in change.items():
                other.ClearField(name)
                if value is not None and name == "bibliography":
                    other.bibliography.extend(value)
                elif value is not None and name in ("context", "scheme"):
                    getattr(other, name).CopyFrom(value)
                elif value is not None:
                    setattr(other, name, value)
            raw = other.SerializeToString()
            return celaut.Signed(body=raw, signature=_key().sign(raw))

        return {
            "good": good,
            "empty": celaut.Signed(),
            "no signature": celaut.Signed(body=good.body),
            "no body": celaut.Signed(signature=good.signature),
            "bad signature": celaut.Signed(body=good.body, signature=bytes(64)),
            "short signature": celaut.Signed(body=good.body, signature=b"x"),
            "body that does not parse": celaut.Signed(body=b"\xff", signature=good.signature),
            "body with more bytes": celaut.Signed(
                body=good.body + b"\x30\x01", signature=good.signature),
            "signed unknown field": celaut.Signed(
                body=good.body + b"\x30\x01", signature=_key().sign(good.body + b"\x30\x01")),
            "no signer": resign(signer=None),
            "short signer": resign(signer=b"abc"),
            "no scheme": resign(scheme=None),
            "unknown scheme": resign(scheme=body.context),
            "other context": resign(context=schemas.schema("celaut.Peer")),
            "no bibliography": resign(bibliography=None),
            "content that does not parse": resign(content=b"\xff"),
        }

    def test_verify_accepts_what_it_accepted(self):
        cases = self._cases()
        self.assertTrue(_old_verify(cases["good"]))
        for name, message in cases.items():
            with self.subTest(name):
                self.assertIs(signed.verify(message), _old_verify(message))
                body = signed.verified_body(message)
                if body is not None:
                    self.assertEqual(body, celaut.Signed.Body.FromString(message.body))

    def test_the_evidence_of_a_fault_is_split_only_when_each_one_verifies(self):
        cases = self._cases()
        for name, message in cases.items():
            with self.subTest(name):
                evidence = celaut.FaultEvidence(evidence=[cases["good"], message])
                split = fault_proofs._split(evidence)
                same_signer = _old_verify(message) and (
                    signed.signer_hex(message) == signed.signer_hex(cases["good"]))
                self.assertEqual(split is not None, same_signer)
                if split is not None:
                    self.assertEqual(split, (signed.signer_hex(message), [],
                                             [cases["good"], message]))

    def test_an_offer_is_read_with_the_bibliography_of_its_body(self):
        offer = celaut.EstimatedCost(valid_until=1)
        terms.set_term(offer.conditions, terms.on_close("stop"))
        sealed = signed.wrap_with(offer, _key())
        body = celaut.Signed.Body.FromString(sealed.body)
        expected = terms.localize(
            celaut.EstimatedCost.FromString(body.content), list(body.bibliography))
        peer = signed.public_bytes(_key()).hex()
        self.assertEqual(signed_offer.verify(sealed, peer), expected)
        self.assertEqual(signed_offer.content(sealed), expected)

    def test_open_signed_opens_only_what_verifies(self):
        for name, message in self._cases().items():
            with self.subTest(name):
                opened = signed.open_signed(message, celaut.Client)
                if opened is None:
                    continue
                self.assertTrue(_old_verify(message))
                self.assertEqual(opened.body, celaut.Signed.Body.FromString(message.body))
        self.assertIsNotNone(signed.open_signed(self._cases()["good"], celaut.Client))
        self.assertIsNone(signed.open_signed(None, celaut.Client))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class WrapTests(unittest.TestCase):

    def setUp(self):
        key = _key()
        public = signed.public_bytes(key).hex()
        for name, value in (("get_identity_mnemonic", "words"),
                            ("get_node_public_key_hex", public),
                            ("_cached_keypair", (public, key))):
            patcher = patch.object(node_identity, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_wrap_signs_the_bytes_of_the_body(self):
        content = celaut.Client(client_id="one" * 100000)
        raw = signed.body_of(content).SerializeToString()
        self.assertEqual(signed.wrap(content),
                         celaut.Signed(body=raw, signature=_key().sign(raw)))

    @in_own_process
    def test_wrap_releases_the_body_message_before_the_signature(self):
        size = 96 * MB
        signed.wrap(celaut.Client(client_id="warm"))  # The caches of the contract.
        content = celaut.Client(client_id="x" * size)
        held = []
        sign_body = signed.sign_body
        before = _rss()

        def measure(raw):
            held.append(_rss() - before)
            return sign_body(raw)

        with patch.object(signed, "sign_body", side_effect=measure):
            signed.wrap(content)
        # One copy, the bytes of the body. With the message too it is two.
        self.assertLess(held[0], size * 3 // 2)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MineTests(unittest.TestCase):

    def _body(self, proof, text=0, context=True, scheme=True):
        body = celaut.Signed.Body(signer=signed.public_bytes(_key()))
        if context:
            body.context.CopyFrom(schemas.schema("celaut.ReputationProof"))
        if scheme:
            body.scheme.CopyFrom(signed.signature_scheme(body.signer))
        if text:
            body.bibliography.add().parts.add().text = b"d" * text
            body.bibliography.add().parts.add().ref = 0
        body.content = proof.SerializeToString()
        return body

    def test_mine_gives_the_bytes_that_it_gave(self):
        cases = ({}, {"text": 100}, {"text": 3 * MB}, {"context": False},
                 {"scheme": False}, {"context": False, "scheme": False, "text": 5})
        for case in cases:
            for ts, bits, start in ((0, 0, 0), (7, 6, 0), (1 << 40, 4, 1 << 33)):
                with self.subTest(case=case, ts=ts, bits=bits, start=start):
                    old, new = (celaut.ReputationProof(ts=ts) for _ in range(2))
                    before, after = self._body(old, **case), self._body(new, **case)
                    raw = offchain_proof.mine(after, new, bits, start=start)
                    self.assertEqual(raw, _old_mine(before, old, bits, start=start))
                    self.assertEqual((new, after), (old, before))
                    self.assertGreaterEqual(
                        offchain_proof.zero_bits(offchain_proof.work_digest(raw)), bits)

    def test_an_empty_content_is_left_out(self):
        old, new = celaut.ReputationProof(), celaut.ReputationProof()
        raw = offchain_proof.mine(self._body(new), new, 0)
        self.assertEqual(raw, _old_mine(self._body(old), old, 0))

    @in_own_process
    def test_the_memory_of_mine_does_not_grow_with_the_tries(self):
        class Stop:
            calls, sizes = 0, []

            def is_set(self):
                self.calls += 1
                self.sizes.append(_rss())
                return self.calls == 16

        proof = celaut.ReputationProof(ts=1)
        proof.opinions.add().content = b"c" * 8192
        stop = Stop()
        self.assertIsNone(offchain_proof.mine(self._body(proof, text=64 * 1024), proof, 255, stop=stop))
        # 15 * 4096 tries. With a write in the message at each try it is more than 400 MB.
        self.assertLess(stop.sizes[-1] - stop.sizes[0], 32 * MB)


if __name__ == "__main__":
    unittest.main()
