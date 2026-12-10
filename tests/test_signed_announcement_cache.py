"""Signing a `GetPeerInfo` answer once per change, not once per caller (issue #304).

A signed announcement is a public object: the node answers with a ``Signed`` Peer, `ts`
guards only against a downgrade to a stale address, nothing from the caller enters the
signed body, and the message is safe to accept from anyone relaying it. So a fresh
signature per caller buys nothing, on an RPC that is unauthenticated and callable at any
rate. These pin that it is not made, and that nothing is given up for it.
"""
import time
import unittest
import unittest.mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.gateway import utils as gateway_utils
    from src.identity import node_identity as ni
    from src.identity import signed as signed_module
    from src.identity.transport_stack import declare_transport
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _announcement(ip="1.2.3.4", port=8080):
    peer = celaut_pb2.Peer()
    declare_transport(peer.uri.add(ip=ip, port=port), prose=False)
    return peer


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SignedAnnouncementCacheTests(unittest.TestCase):
    def setUp(self):
        gateway_utils._signed_peers.clear()
        self.addCleanup(gateway_utils._signed_peers.clear)

    def _counting_signer(self):
        """Wraps the real signer so the count is of real signatures, not of stubs."""
        calls = []
        real = signed_module.sign_body
        patch = unittest.mock.patch.object(
            signed_module, "sign_body", lambda body: (calls.append(body), real(body))[1]
        )
        return calls, patch

    def test_two_identical_announcements_are_signed_once(self):
        calls, patch = self._counting_signer()
        with patch:
            first = gateway_utils._sign_peer(_announcement())
            second = gateway_utils._sign_peer(_announcement())

        self.assertEqual(len(calls), 1)
        self.assertIsNotNone(first)
        self.assertEqual(first.SerializeToString(), second.SerializeToString())

    def test_a_cached_answer_still_verifies(self):
        # The point of caching a signature is that it stays a valid one: what is served
        # the second time has to open exactly as the first did, as a Peer of this node.
        first = gateway_utils._sign_peer(_announcement())
        served = gateway_utils._sign_peer(_announcement())

        opened = signed_module.open_signed(served, celaut_pb2.Peer)
        self.assertIsNotNone(opened)
        self.assertEqual(opened.signer_hex, ni.get_node_public_key_hex())
        self.assertEqual(opened.content.ts, celaut_pb2.Peer.FromString(
            celaut_pb2.Signed.Body.FromString(first.body).content).ts)
        self.assertEqual([uri.ip for uri in opened.content.uri], ["1.2.3.4"])

    def test_changed_content_is_signed_again(self):
        # The cache is keyed on the content digest, which already covers every field
        # that distinguishes one announcement from another -- so a new address
        # invalidates it with nothing here remembering to.
        calls, patch = self._counting_signer()
        with patch:
            gateway_utils._sign_peer(_announcement())
            gateway_utils._sign_peer(_announcement(ip="9.9.9.9"))

        self.assertEqual(len(calls), 2)

    def test_a_declaration_change_is_signed_again(self):
        # Not just the addresses: the digest covers every field of the Peer but `ts` and
        # the expiry of each address, so a change in the payment contracts, the rates,
        # the limits, the resources or the tree of layers has to reach the wire.
        calls, patch = self._counting_signer()
        with patch:
            gateway_utils._sign_peer(_announcement())
            with_limit = _announcement()
            with_limit.limits.add(
                descriptor=celaut_pb2.Descriptor(formal=b"name=a limit"), value=10)
            gateway_utils._sign_peer(with_limit)

        self.assertEqual(len(calls), 2)

    def test_the_cache_expires(self):
        # `ts` is frozen while an answer is re-served, and each URI's advertised expiry
        # counts forward from it, so a cached answer must not be servable forever.
        calls, patch = self._counting_signer()
        with patch:
            gateway_utils._sign_peer(_announcement())
            stale = time.monotonic() + gateway_utils._signed_peer_ttl() + 1
            with unittest.mock.patch.object(time, "monotonic", lambda: stale):
                gateway_utils._sign_peer(_announcement())

        self.assertEqual(len(calls), 2)

    def test_the_ttl_shrinks_with_the_advertised_validity(self):
        # A node telling peers its address is good for ten minutes must not re-serve a
        # ts that has already eaten a meaningful slice of that.
        with unittest.mock.patch.object(
            gateway_utils.env_manager, "get",
            side_effect=lambda k, d=None: 600 if k == "network.ADDRESS_VALIDITY_SECONDS" else d,
        ):
            self.assertLessEqual(gateway_utils._signed_peer_ttl(), 60.0)
            self.assertGreater(gateway_utils._signed_peer_ttl(), 0)

    def test_no_advertised_expiry_leaves_the_ttl_alone(self):
        # The default: nothing in the message ages with `ts`, so the bound is only the
        # staleness one.
        with unittest.mock.patch.object(
            gateway_utils.env_manager, "get",
            side_effect=lambda k, d=None: 0 if k == "network.ADDRESS_VALIDITY_SECONDS" else d,
        ):
            self.assertEqual(gateway_utils._signed_peer_ttl(), 60.0)

    def test_concurrent_first_calls_sign_once(self):
        # gRPC serves GetPeerInfo on several threads, so without the lock two callers
        # arriving together each pay for a signature.
        import threading

        calls, patch = self._counting_signer()
        with patch:
            start = threading.Barrier(4)

            def announce():
                start.wait()
                gateway_utils._sign_peer(_announcement())

            threads = [threading.Thread(target=announce) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        self.assertEqual(len(calls), 1)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TwoAnnouncementShapesShareTheCacheTests(unittest.TestCase):
    """This node announces itself in more than one shape (issue #329).

    `generate_full_node_peer_info` answers GetPeerInfo with every interface;
    `generate_node_peer_info` builds one bridge address per service launch. Their
    digests differ, so a cache with a single slot had each call evicting the other's
    entry, and a node launching instances while serving GetPeerInfo missed every time --
    the case the cache exists for.
    """

    def setUp(self):
        gateway_utils._signed_peers.clear()
        self.addCleanup(gateway_utils._signed_peers.clear)

    _counting_signer = SignedAnnouncementCacheTests._counting_signer

    def test_two_shapes_do_not_evict_each_other(self):
        calls, patch = self._counting_signer()
        with patch:
            for _ in range(2):
                gateway_utils._sign_peer(_announcement(ip="1.2.3.4"))
                gateway_utils._sign_peer(_announcement(ip="10.0.0.1", port=9090))

        # Two shapes, one signature each, however they interleave.
        self.assertEqual(len(calls), 2)

    def test_the_cache_is_bounded(self):
        calls, patch = self._counting_signer()
        with patch:
            for i in range(gateway_utils._SIGNED_PEERS_MAX + 3):
                gateway_utils._sign_peer(_announcement(ip=f"10.0.0.{i}"))

        self.assertLessEqual(
            len(gateway_utils._signed_peers), gateway_utils._SIGNED_PEERS_MAX
        )

    def test_the_oldest_shape_is_the_one_dropped(self):
        # Asked of the behaviour rather than of the dict: what a caller can observe is
        # whether re-serving a shape costs a signature.
        calls, patch = self._counting_signer()
        newest = f"10.0.0.{gateway_utils._SIGNED_PEERS_MAX}"
        with patch:
            for i in range(gateway_utils._SIGNED_PEERS_MAX + 1):
                gateway_utils._sign_peer(_announcement(ip=f"10.0.0.{i}"))
            so_far = len(calls)

            gateway_utils._sign_peer(_announcement(ip=newest))
            self.assertEqual(len(calls), so_far, "the newest shape was not kept")

            gateway_utils._sign_peer(_announcement(ip="10.0.0.0"))
            self.assertEqual(len(calls), so_far + 1, "the oldest shape was not dropped")


if __name__ == "__main__":
    unittest.main()
