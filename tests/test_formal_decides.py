"""The formal of a descriptor decides, never its tags or its prose (#782, #802).

Each class has the tests of one decision of the node. A descriptor with the right formal and
no tags, or false tags, gives the same result. One with the right tag, and another formal or
no formal, does not. When the descriptor comes from a message, the bibliography of the
message is in the order of the sender and in the opposite order.

The decisions about ledgers and payments are not here yet: P6b of #802 adds its classes to
this file.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from protos import celaut_pb2 as celaut
    from src.commands import protocol
    from src.identity import node_identity, transport_stack
    from src.manager import manager, networks
    from src.utils import descriptor_file, network_domain, network_policy, service_report
    from src.virtualizers.microvm import rootfs
    from tests import network_fixtures
    from tests.bibliography_helper import (
        descriptor_of, reversed_bibliography, with_bibliography, with_false_labels,
        without_labels,
    )
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

ONION = "a" * 56 + ".onion"
PEER = "ab" * 32


def _named(tag, formal=None):
    """A descriptor with ``tag``, and with the text ``formal`` if there is one."""
    descriptor = celaut.Descriptor(tags=[tag])
    if formal is not None:
        descriptor.formal.add().text = formal
    return descriptor


def _forms(message):
    """``(name, message)`` for the forms of a message that a node must read as the same."""
    for name, form in (("own labels", message), ("no labels", without_labels(message)),
                       ("false labels", with_false_labels(message))):
        yield name, form
        yield f"{name}, other order", reversed_bibliography(form)


def _peer(ip="1.2.3.4", tag="tcp"):
    """A ``Peer`` in catalog form, with one address that speaks the stack of this node."""
    peer = celaut.Peer()
    transport_stack.declare_transport_stack(peer.uri.add(ip=ip, port=8080), prose=False, tag=tag)
    return peer


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ComponentTests(unittest.TestCase):
    """The one rule for two descriptors."""

    def test_the_formals_decide_and_the_tags_do_not(self):
        same = node_identity.same_declaration
        self.assertTrue(same(_named("a", b"k=1"), _named("b", b"k=1"), [], []))
        self.assertFalse(same(_named("a", b"k=1"), _named("a", b"k=2"), [], []))
        self.assertFalse(same(_named("a", b"k=1"), _named("a"), [], []))
        self.assertFalse(same(_named("a"), _named("a"), [], []))

    def test_no_rule_reads_the_tags(self):
        for module in (node_identity, transport_stack):
            self.assertFalse(hasattr(module, "same_component"), module.__name__)


class _Addresses(unittest.TestCase):
    """A ``Peer`` has no bibliography: the ``Signed.Body`` holds it. Here a ``Service`` holds
    the layers of the address and the bibliography, so that the order can change."""

    def forms(self, peer):
        carrier = celaut.Service()
        slot = carrier.api.slot.add(port=1)
        slot.protocol.extend(peer.uri[0].protocol)
        carrier.bibliography.extend(descriptor_file.message_bibliography([carrier]))
        for name, form in _forms(carrier):
            out = celaut.Peer()
            out.uri.add(ip=peer.uri[0].ip, port=peer.uri[0].port,
                        protocol=form.api.slot[0].protocol)
            yield name, out, form.bibliography


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PeerAddressTests(_Addresses):
    """The transport of an address of a peer, when the node stores it."""

    def setUp(self):
        self.added = []
        patcher = mock.patch.object(
            manager.sc, "add_peer_uri",
            side_effect=lambda uri, peer_id, transport, **kw: self.added.append(transport))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _stored(self, peer, bibliography):
        self.added.clear()
        manager._store_peer_uris(peer, PEER, bibliography)
        return list(self.added)

    def test_the_formal_of_the_root_is_the_transport(self):
        for ip, tag in (("1.2.3.4", "tcp"), (ONION, "tor-onion-v3")):
            for name, peer, bibliography in self.forms(_peer(ip, tag)):
                with self.subTest(tag=tag, form=name):
                    self.assertEqual(self._stored(peer, bibliography), [tag])

    def test_an_onion_tag_on_another_formal_is_not_the_onion_transport(self):
        for name, peer, bibliography in self.forms(_peer("1.2.3.4", "tcp")):
            with self.subTest(form=name):
                peer.uri[0].protocol[0].protocol.tags[:] = ["tor-onion-v3"]
                self.assertEqual(self._stored(peer, bibliography), ["tcp"])
                peer.uri[0].ip = ONION
                self.assertEqual(self._stored(peer, bibliography), [])

    def test_an_onion_root_with_no_formal_is_refused(self):
        for name, peer, bibliography in self.forms(_peer(ONION, "tor-onion-v3")):
            with self.subTest(form=name):
                peer.uri[0].protocol[0].protocol.CopyFrom(_named("tor-onion-v3"))
                self.assertEqual(self._stored(peer, bibliography), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ProtocolReportTests(_Addresses):
    """The word ``match`` of ``nodo protocol`` for a transport."""

    def _match(self, peer, bibliography):
        from src.utils import peer_gossip
        with mock.patch.object(manager, "stored_peer", return_value=peer), \
                mock.patch.object(manager, "verified_peer_public_key", return_value=PEER), \
                mock.patch.object(peer_gossip, "bibliography_of", return_value=bibliography), \
                mock.patch.object(peer_gossip, "signer_of", return_value=PEER):
            return protocol.compare_with(celaut.Signed(), PEER)["uris"][0]["transport"]["match"]

    def test_a_transport_matches_by_its_formal(self):
        for name, peer, bibliography in self.forms(_peer()):
            with self.subTest(form=name):
                self.assertTrue(self._match(peer, bibliography))

    def test_the_right_tag_is_not_a_match(self):
        for formal in (None, b"name=tcp"):
            for name, peer, bibliography in self.forms(_peer()):
                with self.subTest(form=name, formal=formal):
                    peer.uri[0].protocol[0].protocol.CopyFrom(_named("tcp", formal))
                    self.assertFalse(self._match(peer, bibliography))


def _domain(kind, **pairs):
    return celaut.Service.Network(domain=network_domain.domain(kind, pairs))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class NetworkKindTests(unittest.TestCase):
    """How the node resolves a network, and what it says about it: the kind of its domain."""

    def forms(self, network):
        service = celaut.Service(network=[network])
        for name, form in _forms(with_bibliography(service)):
            yield name, form

    def _sources(self, service):
        """The sources that ``resolve_network`` uses for the one network of ``service``."""
        used = []
        found = [celaut.Uri(ip="192.0.2.1", port=443)]
        with mock.patch.object(networks, "_local_peers", return_value=[]), \
                mock.patch.object(networks, "configured_endpoints", return_value=[]), \
                mock.patch.object(networks, "resolve_pow_network",
                                  side_effect=lambda *a, **k: used.append("pow") or []), \
                mock.patch.object(networks, "resolve_domain",
                                  side_effect=lambda *a, **k: used.append("dns") or found):
            networks.resolve_network(network_domain.local_form(
                service.network[0], descriptor_file.bibliography_of(service)), ask_peers=False)
        return used

    def test_the_kind_selects_the_source_and_the_name_does_not(self):
        rows = [
            (_domain("host-name", host="example.com"), ["dns"], "host", True),
            (_domain("celaut-instances", name="example.com"), [], "local", False),
            (_domain("celaut-instances", name="pow:ergo"), [], "local", False),
            (_domain("celaut-instances", name="*"), [], "local", False),
            (network_fixtures.network("pow:ergo"), ["pow"], "pow", True),
            (_domain("all-addresses"), [], "open", True),
        ]
        for network, sources, reach, leaves in rows:
            for name, service in self.forms(network):
                bibliography = descriptor_file.bibliography_of(service)
                with self.subTest(name=network_domain.name_of(network), kind=reach, form=name):
                    self.assertEqual(self._sources(service), sources)
                    self.assertEqual(
                        service_report.reach_of(service.network[0], bibliography), reach)
                    self.assertEqual(network_policy.needs_outside_egress(
                        service.network, bibliography=bibliography) is not None, leaves)

    def test_the_right_tag_with_another_formal_names_no_kind(self):
        for formal in (None, b"class=network"):
            network = _domain("host-name", host="example.com")
            network.domain.descriptor.CopyFrom(_named("host-name", formal))
            for name, service in self.forms(network):
                with self.subTest(formal=formal, form=name):
                    self.assertEqual(self._sources(service), [])

    def test_a_host_that_is_not_valid_gets_no_lookup(self):
        for host in ("localhost", "Example.com"):
            for name, service in self.forms(_domain("host-name", host=host)):
                with self.subTest(host=host, form=name):
                    self.assertEqual(self._sources(service), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class GatewayLayerTests(unittest.TestCase):
    """If a service uses the gateway of the node (``Service.Container.node_protocol``)."""

    RPC = "rpc.ModifyServiceSystemResources"

    def _uses(self, layer):
        """The verdicts for a service whose tree has ``layer`` on top, one for each form."""
        service = celaut.Service()
        stack = transport_stack.gateway_protocol_stack()[:-1] + [layer]
        service.container.node_protocol.extend(transport_stack.layers_of_stack(stack))
        verdicts = {rootfs.service_uses_gateway(service)}
        for _, form in _forms(with_bibliography(service)):
            verdicts.add(rootfs.service_uses_gateway(form))
        self.assertEqual(len(verdicts), 1)
        return verdicts.pop()

    def _part(self, keep=lambda key: True, change=lambda key, value: value, extra=()):
        """The gateway layer of this node with a part of the RPCs and of the messages."""
        ours = node_identity.parse_component_formal(transport_stack.formal_text(
            transport_stack.layer_descriptor("celaut-gateway")))
        part = {key: change(key, value) for key, value in ours.items() if keep(key)}
        return descriptor_of(node_identity.component_formal({**part, **dict(extra)}))

    def _small(self, key):
        return not key.startswith(("rpc.", "schema.", "auth.")) or key == self.RPC

    def test_our_own_layer_with_no_tags(self):
        self.assertTrue(self._uses(transport_stack.layer_descriptor("celaut-gateway")))

    def test_a_smaller_layer_with_no_tags(self):
        self.assertTrue(self._uses(self._part(self._small)))

    def test_a_message_with_less_fields_is_a_part(self):
        key = "schema.celaut.Client"
        cut = self._part(lambda k: self._small(k) or k == key,
                         lambda k, v: v.split(",")[0] if k == key else v)
        self.assertTrue(self._uses(cut))

    def test_a_layer_that_is_not_a_part_is_not_the_gateway(self):
        cases = {
            "another value": self._part(self._small, lambda k, v: "other" if k == self.RPC else v),
            "no RPC": self._part(lambda k: self._small(k) and k != self.RPC),
            "an RPC that the node does not have": self._part(
                self._small, extra={"rpc.Unknown": "x"}),
            "no formal": celaut.Descriptor(),
            "another formal": descriptor_of("name=celaut-gateway"),
            "not key=value": descriptor_of("celaut-gateway"),
        }
        for name, layer in cases.items():
            layer.tags[:] = ["celaut-gateway"]
            with self.subTest(name):
                self.assertFalse(self._uses(layer))


if __name__ == "__main__":
    unittest.main()
