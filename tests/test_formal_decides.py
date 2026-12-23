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
    from src.manager import manager, network_discovery, networks, pow_networks
    from src.utils import (
        architecture_match, descriptor_file, network_domain, network_policy, policies,
        service_report,
    )
    from src.utils.cost_functions import resource_availability, workload_admission
    from src.utils.cost_functions.architecture_resources import question_of_container
    from src.virtualizers.firewall import resolve_slot_transport_protocols
    from src.virtualizers.microvm import rootfs
    from tests import architecture_helper, network_fixtures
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

    def test_two_domains_with_an_empty_formal_are_not_the_same(self):
        network = celaut.Service.Network()
        network.domain.descriptor.tags.append("celaut-instances")
        network.domain.value = b"name=x"
        self.assertFalse(network_domain.same_domain(network, network))
        self.assertFalse(network_domain.grants(network, network))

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
        # The configuration of a hidden node whose services do not use Tor.
        hidden = {network_policy.HIDDEN_RULE: True, network_policy.SERVICE_EGRESS_KEY: False}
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
                    self.assertEqual(network_policy.hidden_mode_rejection(
                        service.network, env_manager=hidden,
                        bibliography=bibliography) is not None, leaves)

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
        message = "schema.celaut.Client"
        cases = {
            "a field that the node does not have": self._part(
                lambda k: self._small(k) or k == message,
                lambda k, v: f"{v},9999:optional:string" if k == message else v),
            "only the comment of an RPC": self._part(
                lambda k: (self._small(k) and k != self.RPC) or k == f"{self.RPC}.doc"),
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

    def test_a_layer_with_a_reference_that_has_no_entry_is_not_the_gateway(self):
        layer = celaut.Descriptor()
        layer.formal.add().text = transport_stack.formal_text(self._part(self._small))
        layer.formal.add().ref = 7
        self.assertFalse(transport_stack.declares_gateway_layer([layer], []))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ErgoSlotTests(unittest.TestCase):
    """The REST slot of a peer of an Ergo network."""

    IP = "203.0.113.5"

    def _peer(self, rest):
        """An ``Instance`` with the P2P slot and a second slot with the layer ``rest``."""
        p2p = transport_stack.layer_descriptor("ergo-p2p")
        return celaut.Instance(
            api=celaut.Service.Api(slot=[
                network_fixtures.slot(port=9030, protocol_stack=[p2p]),
                network_fixtures.slot(port=9099, protocol_stack=[rest]),
            ]),
            uri_slot=[celaut.Instance.Uri_Slot(
                internal_port=port, uri=[celaut.Uri(ip=self.IP, port=port)])
                for port in (9030, 9099)])

    def _urls(self, rest):
        """The addresses to try, when a peer answers with ``rest``: one list for each form."""
        network = network_fixtures.network("pow:ergo")
        answer = with_bibliography(celaut.ConfigurationFile.NetworkResolution(
            network=network, peer_instances=[self._peer(rest)]))
        for name, form in _forms(answer):
            with mock.patch.object(network_discovery.sc, "get_peers_id", return_value=[PEER]), \
                    mock.patch.object(network_discovery, "peer_channel"), \
                    mock.patch.object(manager, "get_client_id_on_other_peer", return_value="c"), \
                    mock.patch.object(network_discovery.BeeClient, "resolve_network",
                                      return_value=form):
                yield name, pow_networks._peer_suggested_endpoints(network)

    def test_the_formal_finds_the_rest_port_of_an_answer(self):
        for name, urls in self._urls(transport_stack.layer_descriptor("ergo-rest")):
            with self.subTest(form=name):
                self.assertEqual(urls, [f"http://{self.IP}:9099"])

    def test_the_tag_does_not_find_the_rest_port_of_an_answer(self):
        for formal in (None, b"name=ergo-rest"):
            for name, urls in self._urls(_named("ergo-rest", formal)):
                with self.subTest(form=name, formal=formal):
                    self.assertEqual(urls, [f"http://{self.IP}:{pow_networks.MAINNET_REST_PORT}"])

    def _granted(self, asked):
        """The ports that the firewall opens for a guest that declares the layer ``asked``."""
        network = network_fixtures.network(
            "pow:ergo", protocol_stack=[asked] if asked is not None else [])
        peer = self._peer(transport_stack.layer_descriptor("ergo-rest"))
        for name, form in _forms(with_bibliography(celaut.Service(network=[network]))):
            local = network_domain.local_form(
                form.network[0], descriptor_file.bibliography_of(form))
            narrowed = pow_networks.narrow_instances_for_local_grant([peer], local)
            yield name, sorted(port for _, port in networks._addresses_of(narrowed))

    def test_a_guest_gets_the_rest_port_only_if_it_asks_with_the_formal(self):
        rest = transport_stack.layer_descriptor("ergo-rest")
        for asked, ports in ((rest, [9030, 9099]), (None, [9030]),
                             (_named("ergo-rest"), [9030]),
                             (_named("ergo-rest", b"name=ergo-rest"), [9030])):
            for name, granted in self._granted(asked):
                with self.subTest(form=name, asked=asked):
                    self.assertEqual(granted, ports)

    def test_a_rest_slot_with_another_tag_is_still_removed(self):
        rest = transport_stack.layer_descriptor("ergo-rest")
        rest.tags[:] = ["ergo-p2p"]
        narrowed = pow_networks.narrow_instances_for_local_grant(
            [self._peer(rest)], network_fixtures.network("pow:ergo"))
        self.assertEqual(networks._addresses_of(narrowed), {(self.IP, 9030)})


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ArchitectureQuestionTests(unittest.TestCase):
    """The architecture that a question about the capacity of this node names."""

    def _answers(self, architecture):
        """If the node says yes, and for which architecture: one value for each form of a
        ``ResourceAvailabilityRequest`` and of the dependency of a workload."""
        request = celaut.ResourceAvailabilityRequest()
        service = celaut.Service()
        if architecture is not None:
            for container in (request.container, service.container):
                container.architecture.CopyFrom(architecture)
        questions = [question_of_container(form.container, form.bibliography)
                     for _, form in _forms(with_bibliography(request))]
        for _, form in _forms(with_bibliography(service)):
            workload = celaut.Service.Workload()
            workload.dependency.service.CopyFrom(form)
            questions.append(workload_admission.group_request(workload))
        answers = set()
        for question in questions:
            with mock.patch.object(resource_availability, "get_resource_availability",
                                   return_value={"can_execute": True}) as ask:
                answer = resource_availability.get_architecture_availability(
                    question, served=["linux/arm64"])
            answers.add((answer["can_execute"],
                         ask.call_args.kwargs["arch"] if ask.called else None))
        return answers

    def test_the_formal_names_the_architecture(self):
        self.assertEqual(self._answers(architecture_helper.descriptor("linux/arm64")),
                         {(True, "linux/arm64")})
        self.assertEqual(self._answers(architecture_helper.descriptor("linux/amd64")),
                         {(False, None)})

    def test_an_architecture_that_the_formal_does_not_name_is_refused(self):
        for architecture in (_named("linux/arm64"), _named("linux/arm64", b"name=other"),
                             celaut.Descriptor()):
            with self.subTest(architecture=architecture):
                self.assertEqual(self._answers(architecture), {(False, None)})

    def test_no_architecture_is_the_native_one(self):
        self.assertEqual(self._answers(None), {(True, None)})


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MessageWithNoLabelsTests(unittest.TestCase):
    """The messages of a peer with no tag and no prose, in any descriptor and in any entry of
    the bibliography: each decision gives the same result as with them.

    P6b (the ledgers and the payments): add the decisions about ``payment_contracts`` to
    these tables, for the ``Service`` and for the peer advertisement."""

    def setUp(self):
        layer = transport_stack.layer_descriptor
        gateway = transport_stack.layers_of_stack(transport_stack.gateway_protocol_stack())
        slots = [network_fixtures.slot(port=9030, protocol_stack=[layer("ergo-p2p")]),
                 network_fixtures.slot(port=9099, protocol_stack=[layer("ergo-rest")])]
        slots[0].policies.append(policies.make(policies.WAKE, b"on_tunnel"))
        pow_ergo = network_fixtures.network("pow:ergo", protocol_stack=[layer("ergo-rest")])
        self.service = celaut.Service(
            api=celaut.Service.Api(slot=slots),
            network=[pow_ergo, _domain("host-name", host="example.com")])
        self.service.container.architecture.CopyFrom(architecture_helper.descriptor("linux/arm64"))
        self.service.container.node_protocol.extend(gateway)
        self.instance = celaut.Instance(api=self.service.api, uri_slot=[
            celaut.Instance.Uri_Slot(internal_port=port, uri=[celaut.Uri(ip="10.0.0.2", port=port)])
            for port in (9030, 9099)])

    def check(self, message, decisions):
        """``decisions`` is ``{name: (function of a message, expected result)}``."""
        for form_name, form in _forms(message):
            for name, (decide, expected) in decisions.items():
                with self.subTest(form=form_name, decision=name):
                    self.assertEqual(decide(form), expected)

    @staticmethod
    def _api(api, bibliography):
        """What the node reads in each slot: the transport and the setting wake."""
        return [(resolve_slot_transport_protocols(slot, bibliography=bibliography).value,
                 policies.slot_access(slot, bibliography).wake) for slot in api.slot]

    def test_a_service(self):
        own = with_bibliography(celaut.Service(network=self.service.network))
        self.check(with_bibliography(self.service), {
            "the gateway": (rootfs.service_uses_gateway, True),
            "the architecture": (architecture_match.canonical_of_service, "linux/arm64"),
            "the slots": (lambda s: self._api(s.api, s.bibliography), self.SLOTS),
            "the networks": (lambda s: [(network_domain.name_of(n, s.bibliography),
                                         service_report.reach_of(n, s.bibliography))
                                        for n in s.network],
                             [("pow:ergo", "pow"), ("example.com", "host")]),
            "an ancestor grants the networks": (
                lambda s: [[networks.match_networks(parent, child, own.bibliography, s.bibliography)
                            for child in s.network] for parent in own.network],
                [[True, False], [False, True]]),
        })

    #: The transport of each slot, and its setting wake.
    SLOTS = [("tcp", "on_tunnel"), ("tcp", "never")]

    def test_a_service_instance(self):
        self.check(with_bibliography(celaut.ServiceInstance(instance=self.instance)), {
            "the slots": (lambda m: self._api(m.instance.api, m.bibliography), self.SLOTS),
            "a member of the network": (
                lambda m: networks._slot_exposes(
                    m.instance.api.slot[1], self.service.network[0], m.bibliography), True),
            "not a member of the network": (
                lambda m: networks._slot_exposes(
                    m.instance.api.slot[0], self.service.network[0], m.bibliography), False),
        })

    def test_a_network_resolution(self):
        def suggested(message):
            with mock.patch.object(network_discovery, "peer_channel"), \
                    mock.patch.object(manager, "get_client_id_on_other_peer", return_value="c"), \
                    mock.patch.object(network_discovery.BeeClient, "resolve_network",
                                      return_value=message), \
                    mock.patch.object(network_discovery.sc, "get_peers_id", return_value=[PEER]):
                return pow_networks._peer_suggested_endpoints(self.service.network[0])
        self.check(with_bibliography(celaut.ConfigurationFile.NetworkResolution(
            network=self.service.network[0], peer_instances=[self.instance])), {
            "the kind": (lambda m: network_domain.kind_of(m.network, m.bibliography),
                         "proof-of-work"),
            "the REST port of the peer": (suggested, ["http://10.0.0.2:9099"]),
            "the slots": (lambda m: self._api(m.peer_instances[0].api, m.bibliography), self.SLOTS),
        })

    def test_the_advertisement_of_a_peer(self):
        def stored(peer, bibliography):
            with mock.patch.object(manager.sc, "add_peer_uri") as add:
                manager._store_peer_uris(peer, PEER, bibliography)
            return [call.kwargs["transport"] for call in add.call_args_list]

        for ip, tag in (("1.2.3.4", "tcp"), (ONION, "tor-onion-v3")):
            peer = _peer(ip, tag)
            # ``Signed.Body.bibliography`` is the one of the message inside: a ``Service``
            # holds the layers and the bibliography while the labels and the order change.
            carrier = celaut.Service(api=celaut.Service.Api(slot=[
                celaut.Service.Api.Slot(port=1, protocol=peer.uri[0].protocol)]))
            for name, form in _forms(with_bibliography(carrier)):
                sent = celaut.Peer(uri=[celaut.Uri(
                    ip=ip, port=8080, protocol=form.api.slot[0].protocol)])
                with self.subTest(form=name, transport=tag):
                    self.assertTrue(transport_stack.speaks_our_transport_stack(
                        sent.uri[0], form.bibliography))
                    self.assertEqual(stored(sent, form.bibliography), [tag])


if __name__ == "__main__":
    unittest.main()
