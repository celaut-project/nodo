"""``nodo protocol``: what this node declares, and how a peer's declaration compares.

The command reads no wire of its own: the declaration is built by the same functions
the announcement is, and the comparison is the node's own (the parts of each
descriptor, never its name). These pin that it stays so -- that the document it prints is what peers
receive, and that its verdict is the one ``add_peer_instance`` would reach.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.commands import protocol
    from src.identity import transport_stack
    from src.utils import descriptor_file
    from tests.bibliography_helper import descriptor_of
    from src.manager import manager
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _peer(*, stack=True, scheme=None, change=None):
    """A Signed Peer from the signer "ab" * 32. Not signed: the tests patch the check."""
    from src.identity import schemas, signed

    peer = celaut_pb2.Peer()
    uri = peer.uri.add(ip="1.2.3.4", port=8080)
    transport_stack.declare_transport_stack(uri)
    if not stack:
        uri.protocol[0].ClearField("above")
    if change:
        change(peer)
    body = celaut_pb2.Signed.Body(
        context=schemas.schema("celaut.Peer"),
        signer=bytes.fromhex("ab" * 32),
        scheme=scheme if scheme is not None else signed.signature_scheme(),
    )
    body.bibliography.extend(signed.signed_bibliography(
        [body, peer], schemas.documents("celaut.Peer")))
    body.content = peer.SerializeToString()
    return celaut_pb2.Signed(body=body.SerializeToString(), signature=b"x")


def _edit(descriptor, change):
    """Change the text of a formal (it has text parts and references)."""
    changed = False
    for part in descriptor.parts:
        if part.WhichOneof("part") == "text":
            text = change(bytes(part.text))
            changed = changed or text != part.text
            part.text = text
    if not changed:
        raise AssertionError("the change did not change the formal")


def _append(descriptor, text):
    """Add ``text`` at the end of a formal, in the normal form."""
    if descriptor.parts and descriptor.parts[-1].WhichOneof("part") == "text":
        descriptor.parts[-1].text = bytes(descriptor.parts[-1].text) + text
    else:
        descriptor.parts.add().text = text


def _layer(peer, position):
    layer = peer.uri[0].protocol[0]
    for _ in range(position):
        layer = layer.above[0]
    return layer


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OwnDeclarationTests(unittest.TestCase):
    def test_it_is_the_stack_peers_receive(self):
        declared = protocol.own_declaration()["protocol_stack"]
        announced = transport_stack.node_transport_stack()
        self.assertEqual(
            [(d["tags"], d["formal"].encode()) for d in declared],
            [([descriptor_file.label(c)], descriptor_file.formal_text(c)) for c in announced],
        )


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ComparisonTests(unittest.TestCase):
    def setUp(self):
        from src.utils.peer_gossip import signer_of

        patcher = mock.patch.object(
            manager, "verified_peer_public_key", side_effect=lambda p: signer_of(p)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_peer_speaking_our_stack_is_compatible(self):
        report = protocol.compare_with(_peer(), "ab" * 32)
        self.assertTrue(report["compatible"])
        self.assertEqual(
            [l["status"] for l in report["uris"][0]["layers"]], ["match"] * 5
        )

    def test_a_different_layer_makes_it_incompatible_and_says_where(self):
        def change(peer):
            tls = _layer(peer, 1).protocol
            _edit(tls, lambda text: text.replace(b"protocol name h2", b"protocol name h3"))
        report = protocol.compare_with(_peer(change=change), "ab" * 32)
        self.assertFalse(report["compatible"])
        layer = next(l for l in report["uris"][0]["layers"] if "tls" in l["tags"])
        self.assertEqual(list(layer["formal_difference"]), ["alpn"])

    def test_a_peer_with_one_rpc_more_is_another_protocol(self):
        # REASON 2.5: exact bytes. A subset check is a decision of a party (stage 3).
        def change(peer):
            gateway = _layer(peer, 5).protocol
            _append(gateway, b"\nrpc.ZNewMethod=in:1=celaut.Client;out:;auth:none")
        report = protocol.compare_with(_peer(change=change), "ab" * 32)
        self.assertFalse(report["compatible"])
        layer = report["uris"][0]["layers"][-1]
        self.assertEqual(layer["status"], "differs")
        self.assertEqual(
            layer["formal_difference"],
            {"rpc.ZNewMethod": {"ours": None, "theirs": "in:1=celaut.Client;out:;auth:none"}},
        )

    def test_an_undeclared_stack_is_not_compatible(self):
        report = protocol.compare_with(_peer(stack=False), "ab" * 32)
        self.assertFalse(report["compatible"])
        self.assertEqual({l["status"] for l in report["uris"][0]["layers"]}, {"missing"})

    def test_an_undeclared_signature_scheme_is_not_compatible(self):
        peer = _peer(scheme=celaut_pb2.Descriptor())
        report = protocol.compare_with(peer, "ab" * 32)
        self.assertFalse(report["signature_scheme"]["declares_scheme"])
        self.assertFalse(report["compatible"])

    def test_another_signature_scheme_is_not_compatible(self):
        peer = _peer(scheme=descriptor_of(b"class=signature-scheme"))
        report = protocol.compare_with(peer, "ab" * 32)
        self.assertFalse(report["signature_scheme"]["speaks"])
        self.assertFalse(report["compatible"])

    def test_a_udp_only_peer_is_not_compatible(self):
        from src.utils import descriptor_file

        def change(peer):
            peer.uri[0].protocol[0].protocol.CopyFrom(
                descriptor_file.load_message("protocols/address/udp.descriptor")
            )
        self.assertFalse(protocol.compare_with(_peer(change=change), "ab" * 32)["compatible"])

    def test_a_signature_that_does_not_verify_is_not_compatible(self):
        with mock.patch.object(manager, "verified_peer_public_key", return_value=None):
            report = protocol.compare_with(_peer(), "ab" * 32)
        self.assertFalse(report["signature_verifies"])
        self.assertTrue(report["uris"][0]["speaks"])
        self.assertFalse(report["compatible"])

    def test_an_address_held_by_another_identity_is_not_compatible(self):
        report = protocol.compare_with(_peer(), "cd" * 32)
        self.assertFalse(report["identity_matches"])
        self.assertFalse(report["compatible"])

    def test_an_unknown_holder_is_not_compatible(self):
        report = protocol.compare_with(_peer(), None)
        self.assertFalse(report["identity_matches"])
        self.assertFalse(report["compatible"])

    def test_an_address_has_a_port_of_ascii_digits(self):
        """Read as ``grpc_transport.split_target`` reads it: ``str.isdigit`` took
        ``"\u0661\u0662"``, and the target then went to the address path."""
        self.assertTrue(protocol._looks_like_address("1.2.3.4:8080"))
        self.assertTrue(protocol._looks_like_address("[::1]:8080"))
        for target in ("1.2.3.4:\u0661\u0662", "1.2.3.4:\u00b2", "1.2.3.4:+80",
                       "1.2.3.4:080", "1.2.3.4:", "ab" * 32):
            with self.subTest(target=target):
                self.assertFalse(protocol._looks_like_address(target))

    def test_the_help_says_an_address_gets_a_client(self):
        from src.commands import help as help_command

        line = next(l for l in help_command.render_help().splitlines() if "protocol [<peer>]" in l)
        self.assertIn("client", line)
        self.assertLess(len(line), 80)


if __name__ == "__main__":
    unittest.main()
