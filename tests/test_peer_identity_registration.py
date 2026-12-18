"""Peer registration under node identity (#236, #699): what a Signed Peer may and may
not do to our stored view of a peer. The signer of the ``Signed`` is the identity of the
peer (REASON 6.2), and the signature covers the exact bytes of the body.

These pin the defects found reviewing the first cut of the implementation: a relayed
announcement with a swapped payment contract, and a superseded address never being
dropped. They also pin that an identity is *mandatory* -- an announcement the node
cannot attribute to a key is refused outright rather than registered under a random id.
"""
import os
import sqlite3
import tempfile
import unittest
import unittest.mock
from uuid import uuid4

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config

    # The node modules read the configuration when they are imported. Without this, the
    # import fails in a checkout with no config.yaml, every test here is skipped, and a
    # test that uses this fixture (test_architecture_resources) fails with a NameError.
    load_example_config()
    from mnemonic import Mnemonic

    from protos import celaut_pb2
    from src.database import migrate
    from src.database.sql_connection import SQLConnection
    from src.identity import node_identity as ni
    from src.identity.transport_stack import declare_transport_stack
    from src.reputation_system.bip_wallet_verification import (
        bip_schnorr_sign,
        derive_compressed_pubkey,
    )
    import src.manager.manager as manager
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


class _PeerFixture:
    """Shared by every test class below: a file-backed DB and a signing identity."""

    def setUp(self):
        # A file-backed DB: parts of the registration path go through
        # query_interface.fetch_query, which opens its own connection to DATABASE_FILE
        # and cannot see an in-memory one.
        handle, self.db_path = tempfile.mkstemp(suffix=".sqlite")
        os.close(handle)
        self._orig_db = manager.sc  # keep the module-level singleton reference
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        migrate.create_tables(self.conn.cursor())
        self.conn.commit()
        self._orig_conn = SQLConnection._connection
        SQLConnection._connection = self.conn

        import src.database.query_interface as qi
        self._orig_qi_db = qi.DATABASE_FILE
        qi.DATABASE_FILE = self.db_path

        self.mnemonic = Mnemonic("english").generate(strength=128)
        self.pubkey, self._private_key = ni._cached_keypair(self.mnemonic)

    def tearDown(self):
        import src.database.query_interface as qi
        qi.DATABASE_FILE = self._orig_qi_db
        SQLConnection._connection = self._orig_conn
        self.conn.close()
        os.unlink(self.db_path)

    def _content(self, uris, *, contract=b"HONEST", transport="tcp"):
        """A Peer with these addresses, each with the tree of layers of this node.

        ``transport`` is the root of the tree: ``tcp`` (the stack of this node), ``udp``
        (the file of the contract) or any other name (a layer that no node knows).
        """
        from src.utils import descriptor_file

        peer = celaut_pb2.Peer()
        for ip, port in uris:
            uri = peer.uri.add(ip=ip, port=port)
            declare_transport_stack(uri, prose=False)
            if transport != "tcp":
                root = uri.protocol[0].protocol
                if transport == "udp":
                    root.CopyFrom(descriptor_file.load_message("protocols/address/udp.descriptor"))
                else:
                    from tests.bibliography_helper import descriptor_of
                    root.CopyFrom(descriptor_of(f"class=layer\nname={transport}", [transport]))
        rate = peer.payment_contracts.add()
        rate.contract.ledger.formal.add().text = contract
        rate.mu_per_unit.n = "1"
        return peer

    def _sign(self, peer, ts=100, *, scheme=None, context=None, key=None):
        """``peer`` in a ``Signed``, signed the way a real node signs it."""
        from src.identity import schemas, signed as signed_mod

        peer.ts = ts
        body = self._body(peer, context=context, scheme=scheme)
        body_bytes = body.SerializeToString()
        return celaut_pb2.Signed(
            body=body_bytes, signature=(key or self._private_key).sign(body_bytes)
        )

    def _body(self, peer, *, context=None, scheme=None):
        """The ``Signed.Body`` of ``peer``, with the bibliography that a node writes.

        ``peer`` is in catalog form. A copy of it is kept, so that ``_tamper`` can change it
        and write the body again.
        """
        from src.identity import schemas, signed as signed_mod

        self._catalog_peer = celaut_pb2.Peer()
        self._catalog_peer.CopyFrom(peer)
        wire = celaut_pb2.Peer()
        wire.CopyFrom(peer)
        body = celaut_pb2.Signed.Body(
            context=context if context is not None else schemas.schema("celaut.Peer"),
            signer=bytes.fromhex(self.pubkey),
            scheme=scheme if scheme is not None else signed_mod.signature_scheme(),
        )
        body.bibliography.extend(signed_mod.signed_bibliography(
            [body, wire], schemas.documents("celaut.Peer") + schemas.documents("celaut.Client")))
        body.content = wire.SerializeToString()
        return body

    def _peer(self, uris, *, signed=True, ts=100, contract=b"HONEST", transport="tcp"):
        """A Signed Peer. With ``signed`` false the signature is empty: not signed."""
        envelope = self._sign(self._content(uris, contract=contract, transport=transport), ts)
        if not signed:
            envelope.ClearField("signature")
        return envelope

    def _tamper(self, envelope, change):
        """``envelope`` with ``change`` applied to its Peer (in catalog form), and the old
        signature kept. The new body has a bibliography that fits its content."""
        peer = celaut_pb2.Peer()
        peer.CopyFrom(self._catalog_peer)
        change(peer)
        body = self._body(peer)
        return celaut_pb2.Signed(body=body.SerializeToString(), signature=envelope.signature)

    def _uris(self, peer_id):
        return sorted(
            row[0] for row in self.conn.execute(
                "SELECT ip FROM uri WHERE peer_id = ?", (peer_id,)
            ).fetchall()
        )


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PeerIdentityRegistrationTests(_PeerFixture, unittest.TestCase):
    def test_signed_peer_is_identified_by_its_signer(self):
        self.assertEqual(manager.add_peer_instance(self._peer([("10.0.0.1", 9999)])), self.pubkey)

    def test_swapped_payment_contract_is_rejected(self):
        def swap(peer):
            ledger = peer.payment_contracts[0].contract.ledger
            del ledger.formal[:]
            ledger.formal.add().text = b"ATTACKER"
        peer = self._tamper(self._peer([("10.0.0.1", 9999)]), swap)
        self.assertIsNone(manager.verified_peer_public_key(peer))

    def test_injected_address_is_rejected(self):
        peer = self._tamper(
            self._peer([("10.0.0.1", 9999)]), lambda p: p.uri.add(ip="6.6.6.6", port=9999)
        )
        self.assertIsNone(manager.verified_peer_public_key(peer))

    def test_downgraded_transport_is_rejected(self):
        from src.utils import descriptor_file

        def downgrade(peer):
            peer.uri[0].protocol[0].protocol.CopyFrom(
                descriptor_file.load_message("protocols/address/udp.descriptor")
            )
        peer = self._tamper(self._peer([("10.0.0.1", 9999)]), downgrade)
        self.assertIsNone(manager.verified_peer_public_key(peer))

    def test_a_forged_message_cannot_hijack_an_identified_peer(self):
        self.assertEqual(
            manager.add_peer_instance(self._peer([("10.0.0.1", 9999)])), self.pubkey
        )
        honest = self.conn.execute(
            "SELECT advertisement FROM peer WHERE id=?", (self.pubkey,)
        ).fetchone()[0]

        forged = self._peer([("10.0.0.1", 9999)], ts=200, contract=b"ATTACKER")
        forged.signature = b"not-a-signature"
        manager.add_peer_instance(forged)

        self.assertEqual(
            self.conn.execute(
                "SELECT advertisement FROM peer WHERE id=?", (self.pubkey,)
            ).fetchone()[0],
            honest,
            "an unsigned announcement overwrote a verified peer's advertisement",
        )

    def test_the_advertisement_is_the_signed_message_with_its_documents_as_blocks(self):
        import shutil
        import tempfile
        from unittest import mock

        from bee_rpc.utils import Enviroment
        from src.utils import descriptor_blocks

        directory = tempfile.mkdtemp(prefix="peer-identity-blocks-") + "/"
        self.addCleanup(shutil.rmtree, directory, True)
        envelope = self._peer([("10.0.0.1", 9999)])
        with mock.patch.object(Enviroment, "block_dir", directory):
            manager.add_peer_instance(envelope)
            stored = self.conn.execute(
                "SELECT advertisement FROM peer WHERE id=?", (self.pubkey,)
            ).fetchone()[0]
            # The documents are block pointers, and the expanded body is the signed one.
            self.assertLess(len(stored), len(envelope.SerializeToString()))
            self.assertEqual(descriptor_blocks.expand_signed(stored), envelope)
            self.assertEqual(manager.stored_peer(stored).uri[0].ip, "10.0.0.1")

    def test_an_address_whose_transport_is_unusable_is_not_kept(self):
        manager.add_peer_instance(self._peer([("5.6.7.8", 9999)], ts=100))
        manager.add_peer_instance(
            self._peer([("5.6.7.8", 9999)], ts=200, transport="carrier-pigeon")
        )
        self.assertEqual(self._uris(self.pubkey), [])

    def test_an_address_that_speaks_another_stack_is_not_kept(self):
        # udp is a transport that this host knows, but the stack of the node is on tcp.
        manager.add_peer_instance(self._peer([("10.0.0.1", 9999)], transport="udp"))
        self.assertEqual(self._uris(self.pubkey), [])

    def test_an_unsigned_peer_is_not_registered_at_all(self):
        self.assertIsNone(manager.add_peer_instance(self._peer([("10.0.0.1", 9999)], signed=False)))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM peer").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM uri").fetchone()[0], 0)

    def test_a_badly_signed_peer_is_not_registered_at_all(self):
        peer = self._peer([("10.0.0.1", 9999)])
        peer.signature = b"not-a-signature"
        self.assertIsNone(manager.add_peer_instance(peer))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM peer").fetchone()[0], 0)

    def test_a_peer_not_in_a_signed_is_refused(self):
        self.assertIsNone(manager.add_peer_instance(self._content([("10.0.0.1", 9999)])))

    def test_a_peer_signing_with_another_scheme_is_refused(self):
        from tests.bibliography_helper import descriptor_of
        # A reader that cannot verify the scheme reads the message as not signed.
        for scheme in (
            celaut_pb2.Descriptor(tags=["ed25519"]),
            descriptor_of(b"class=signature-scheme\nname=x", ["ed25519ph"]),
        ):
            peer = self._sign(self._content([("10.0.0.1", 9999)]), scheme=scheme)
            self.assertIsNone(manager.verified_peer_public_key(peer))
            self.assertIsNone(manager.add_peer_instance(peer))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM peer").fetchone()[0], 0)

    def test_the_scheme_is_compared_by_its_formal_not_its_tags_or_prose(self):
        from src.identity import signed as signed_mod

        ours = signed_mod.signature_scheme()
        reworded = celaut_pb2.Descriptor(tags=["other"], prose="other words", formal=ours.formal)
        peer = self._sign(self._content([("10.0.0.1", 9999)]), scheme=reworded)
        self.assertEqual(manager.verified_peer_public_key(peer), self.pubkey)

    def test_a_context_that_is_not_the_schema_of_peer_is_refused(self):
        from src.identity import schemas

        for context in (celaut_pb2.Descriptor(), schemas.schema("celaut.Client")):
            peer = self._sign(self._content([("10.0.0.1", 9999)]), context=context)
            self.assertIsNone(manager.verified_peer_public_key(peer))

    def test_the_announcement_of_this_node_is_refused(self):
        with unittest.mock.patch.object(ni, "get_node_public_key_hex", return_value=self.pubkey):
            self.assertIsNone(manager.add_peer_instance(self._peer([("10.0.0.1", 9999)])))

    def test_every_stored_peer_id_is_a_public_key(self):
        for signed in (False, True):
            manager.add_peer_instance(self._peer([("10.0.0.1", 9999)], signed=signed))
        ids = [row[0] for row in self.conn.execute("SELECT id FROM peer").fetchall()]
        self.assertEqual(ids, [self.pubkey])
        for peer_id in ids:
            self.assertIsNotNone(ni.normalize_public_key_hex(peer_id))

    def test_accept_peer_refresh_requires_a_signature_from_that_identity(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)], ts=100))

        self.assertTrue(
            manager.accept_peer_refresh(self._peer([("1.2.3.4", 9999)], ts=300), self.pubkey)
        )
        self.assertFalse(
            manager.accept_peer_refresh(
                self._peer([("9.9.9.9", 9999)], signed=False, ts=400), self.pubkey
            ),
            "an unsigned GetPeerInfo response was accepted as a peer's own",
        )
        other_key = ni._cached_keypair(Mnemonic("english").generate(strength=128))[1]
        forged = self._sign(self._content([("9.9.9.9", 9999)]), ts=400, key=other_key)
        self.assertFalse(manager.accept_peer_refresh(forged, self.pubkey))
        self.assertFalse(
            manager.accept_peer_refresh(self._peer([("1.2.3.4", 9999)], ts=200), self.pubkey),
            "a stale ts was accepted",
        )
        self.assertEqual(self._uris(self.pubkey), ["1.2.3.4"])

    def test_a_newer_signed_announcement_drops_superseded_addresses(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)], ts=100))
        manager.add_peer_instance(self._peer([("5.6.7.8", 9999)], ts=200))
        self.assertEqual(self._uris(self.pubkey), ["5.6.7.8"])

    def test_several_addresses_in_one_announcement_are_all_kept(self):
        manager.add_peer_instance(
            self._peer([("5.6.7.8", 9999), ("9.9.9.9", 9999)], ts=100)
        )
        self.assertEqual(self._uris(self.pubkey), ["5.6.7.8", "9.9.9.9"])

    def test_a_replayed_announcement_cannot_prune_addresses(self):
        manager.add_peer_instance(self._peer([("5.6.7.8", 9999)], ts=200))
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)], ts=100))
        self.assertEqual(self._uris(self.pubkey), ["5.6.7.8"])

    def test_registration_is_idempotent(self):
        manager.add_peer_instance(self._peer([("5.6.7.8", 9999)], ts=100))
        manager.add_peer_instance(self._peer([("5.6.7.8", 9999)], ts=200))
        self.assertEqual(self._uris(self.pubkey), ["5.6.7.8"])
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM uri WHERE peer_id=?", (self.pubkey,)
            ).fetchone()[0], 1
        )


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class AssociateClientTests(_PeerFixture, unittest.TestCase):
    """associate_client_with_peer -- the deferred half of the binding of a client to a
    peer, a Signed Client (issue #428), and the AssociateClient RPC's own reason for existing: a
    peer this node does not know yet (the case at `GenerateClient` time, before
    `IntroducePeer` has run) must not bind, and later, once it is known, must.
    """

    def _client_id(self) -> str:
        return manager.generate_client(client_seed=uuid4().hex).client_id

    def _binding(self, client_id: str, key=None):
        """The Signed Client of the peer over ``client_id``."""
        from src.identity import signed
        return signed.wrap_with(celaut_pb2.Client(client_id=client_id),
                                key or self._private_key)

    def test_binds_once_the_peer_is_already_known(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)]))
        client_id = self._client_id()

        bound, reason = manager.associate_client_with_peer(client_id, self._binding(client_id))

        self.assertTrue(bound)
        self.assertEqual(reason, "")
        self.assertEqual(manager.sc.get_peer_local_client_id(peer_id=self.pubkey), client_id)
        self.assertEqual(manager.sc.get_peer_id_by_local_client(client_id=client_id), self.pubkey)

    def test_refuses_a_peer_this_node_does_not_know_yet(self):
        # The exact case connect()'s self-announce hits at GenerateClient time, before
        # IntroducePeer has registered this node as a peer there: nothing to bind to.
        client_id = self._client_id()

        bound, reason = manager.associate_client_with_peer(client_id, self._binding(client_id))

        self.assertFalse(bound)
        self.assertIn("does not know", reason)
        self.assertIsNone(manager.sc.get_peer_local_client_id(peer_id=self.pubkey))

    def test_refuses_a_signature_that_does_not_verify(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)]))
        client_id = self._client_id()

        binding = self._binding(client_id)
        binding.signature = b"\x00" * 64

        bound, reason = manager.associate_client_with_peer(client_id, binding)

        self.assertFalse(bound)
        self.assertIn("a Signed Client that verifies", reason)

    def test_refuses_a_binding_for_another_client_id(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)]))
        client_id = self._client_id()

        bound, reason = manager.associate_client_with_peer(client_id, self._binding("another"))

        self.assertFalse(bound)
        self.assertIn("another client_id", reason)

    def test_refuses_no_binding(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)]))
        bound, reason = manager.associate_client_with_peer(self._client_id(), None)
        self.assertFalse(bound)
        self.assertIn("Signed Client is required", reason)

    def test_refuses_an_unknown_client_id(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)]))

        bound, reason = manager.associate_client_with_peer(uuid4().hex, self._binding("x"))

        self.assertFalse(bound)
        self.assertIn("no such client_id", reason)

    def test_reapplying_the_same_binding_is_harmless(self):
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)]))
        client_id = self._client_id()
        binding = self._binding(client_id)

        first = manager.associate_client_with_peer(client_id, binding)
        second = manager.associate_client_with_peer(client_id, binding)

        self.assertEqual(first, (True, ""))
        self.assertEqual(second, (True, ""))

    def test_generate_client_still_binds_opportunistically_when_the_peer_is_already_known(self):
        from src.identity import signed
        # _created_client's own pre-existing behaviour, now delegated to
        # associate_client_with_peer -- must keep working unchanged for every caller
        # that already had a registered peer at mint time (chat, metrics, the
        # balancer, delegate execution).
        manager.add_peer_instance(self._peer([("1.2.3.4", 9999)]))
        seed = uuid4().hex

        created = manager.generate_client_or_pow_required(
            client_seed=seed,
            binding=signed.wrap_with(celaut_pb2.Client(client_seed=seed), self._private_key),
        )

        self.assertEqual(manager.sc.get_peer_local_client_id(peer_id=self.pubkey), created.client_id)


if __name__ == "__main__":
    unittest.main()
