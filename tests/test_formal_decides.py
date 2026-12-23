"""The formal of a descriptor decides, never its tags or its prose (#782, #802).

Each class has the tests of one decision of the node. A descriptor with the right formal and
no tags, or false tags, gives the same result. One with the right tag, and another formal or
no formal, does not. When the descriptor comes from a message, the bibliography of the
message is in the order of the sender and in the opposite order.
"""
import contextlib
import sqlite3
import tempfile
import unittest
from hashlib import sha3_256
from types import SimpleNamespace
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from protos import celaut_pb2 as celaut
    from src.commands import protocol
    from src.database import migrate
    from src.database.sql_connection import SQLConnection
    from src.gateway import gateway
    from src.identity import node_identity, transport_stack
    from src.manager import manager, network_discovery, networks, pow_networks
    from src.payment_system import ledgers, mu_conversion, payee, payment_process
    from src.payment_system.contracts import registry
    from src.payment_system.contracts.simulator import interface as simulator
    from src.utils import (
        architecture_match, descriptor_file, descriptor_store, ledger_descriptors, network_domain,
        network_policy, peer_gossip, policies, service_report,
    )
    from src.utils.contract_xattrs import set_script, set_token_id
    from src.utils.cost_functions import resource_availability, workload_admission
    from src.utils.cost_functions.architecture_resources import question_of_container
    from src.utils.payment_protocol import contract_protocol_id, protocol_hash
    from src.utils.utils import from_amount, to_amount
    from src.virtualizers.firewall import resolve_slot_transport_protocols
    from src.virtualizers.microvm import rootfs
    from tests import architecture_helper, network_fixtures
    from tests.bibliography_helper import (
        descriptor_of, parsed, reversed_bibliography, with_bibliography, with_false_labels,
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


MAINNET, TESTNET = "bitcoin-mainnet", "bitcoin-testnet"
SCRIPT = b"\x00\x14" + b"\x11" * 20


def _ledger(name):
    return descriptor_file.load_message(f"ledgers/{name}.descriptor")


def _contract(ledger, script=SCRIPT, asset="BTC", protocol=None):
    """A payment contract in catalog form: ``ledger`` with the Bitcoin payment protocol."""
    contract = celaut.Contract(
        ledger=ledger, protocol=protocol or ledger_descriptors.bitcoin_payment_protocol())
    set_script(contract, script)
    set_token_id(contract, asset)
    return contract


def _payments(contract):
    """``(name, Payment)`` for the forms of a payment into ``contract``."""
    yield from _forms(with_bibliography(celaut.Payment(contract=contract, deposit_token="t")))


def _bad_ledgers():
    """``(name, ledger)`` for ledgers with the right tag that are not the right ledger."""
    other_network = _ledger(TESTNET)
    other_network.tags[:] = [MAINNET]
    no_formal = _ledger(MAINNET)
    no_formal.ClearField("formal")
    yield "another network", other_network
    yield "no formal", no_formal
    yield "an unknown formal", _named(MAINNET, b"name=" + MAINNET.encode())


class _Database(unittest.TestCase):
    """A database in memory with the tables of the node."""

    def setUp(self):
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)
        migrate.create_tables(self.connection.cursor())
        self.sql = SQLConnection()
        patcher = mock.patch.object(SQLConnection, "_connection", self.connection)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The configuration of an earlier test can name the storage of the real node.
        store = tempfile.TemporaryDirectory(prefix="descriptor-store-")
        self.addCleanup(store.cleanup)
        self.use(mock.patch.object(descriptor_store, "store_dir", return_value=store.name))

    def use(self, *patchers):
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def rows(self):
        return [dict(row) for row in self.connection.execute("SELECT * FROM contract_instance")]

    def store(self, message, rate=1, peer_id=PEER):
        self.sql.add_contract(message.contract, peer_id=peer_id, mu_per_unit=rate,
                              bibliography=message.bibliography)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerFileTests(unittest.TestCase):
    """The local name of a ledger is the name of its file."""

    def test_the_name_does_not_need_the_tags_of_the_file(self):
        load = descriptor_file.load_message
        for labels in (without_labels, with_false_labels):
            with mock.patch.object(ledger_descriptors.descriptor_file, "load_message",
                                   side_effect=lambda rel: labels(load(rel))):
                for name in (MAINNET, "ergo-mainnet"):
                    ledger = ledger_descriptors.payment_ledger(name)
                    self.assertEqual(ledger.formal, _ledger(name).formal)
                    self.assertIsNotNone(
                        ledger_descriptors.payment_ledger(name), (labels.__name__, name))
                self.assertIsNotNone(ledger_descriptors.reputation_ledger("ergo-mainnet"))
                self.assertIsNone(ledger_descriptors.payment_ledger(TESTNET))

    def test_each_file_has_its_own_key_and_the_key_gives_the_name(self):
        names = [MAINNET, TESTNET, "bitcoin-signet", "bitcoin-regtest", "ergo-mainnet",
                 "simulated"]
        keys = {ledger_descriptors.ledger_key(_ledger(name)): name for name in names}
        self.assertEqual(len(keys), len(names))
        for key, name in keys.items():
            self.assertEqual(ledger_descriptors.ledger_name(key), name)
        self.assertEqual(ledger_descriptors.ledger_name("no-file"), "no-file")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerRegistrationTests(unittest.TestCase):
    """The payment contracts of a peer that the node stores (``manager._accept_contract``)."""

    def _accepted(self, message):
        return manager._accept_contract(message.contract, PEER, message.bibliography)

    def test_a_known_ledger_is_registered_by_its_formal(self):
        for name, message in _payments(_contract(_ledger(MAINNET))):
            with self.subTest(form=name):
                self.assertTrue(self._accepted(message))

    def test_the_right_tag_is_not_registered(self):
        for reason, ledger in _bad_ledgers():
            for name, message in _payments(_contract(ledger)):
                # The false tag of a form is replaced: the tag of each form is the right one.
                message.contract.ledger.tags[:] = [MAINNET]
                with self.subTest(reason=reason, form=name):
                    self.assertFalse(self._accepted(message))

    def test_the_protocol_must_be_the_one_of_the_ledger(self):
        ergo = ledger_descriptors.ergo_payment_protocol()
        for name, message in _payments(_contract(_ledger(MAINNET), protocol=ergo)):
            with self.subTest(form=name):
                self.assertFalse(self._accepted(message))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerDatabaseTests(_Database):
    """The key of a ledger in ``contract_instance``."""

    def setUp(self):
        super().setUp()
        self.hash = protocol_hash(ledger_descriptors.bitcoin_payment_protocol())

    def test_the_forms_of_one_contract_are_one_row(self):
        ledger = _ledger(MAINNET)
        for rate, (name, message) in enumerate(_payments(_contract(ledger)), start=1):
            with self.subTest(form=name):
                self.store(message, rate)
                self.assertEqual(len(self.rows()), 1)
                self.assertEqual(
                    self.sql.get_peer_contract_rate(PEER, self.hash, ledger), rate)
                self.assertEqual(
                    list(self.sql.get_peer_contract_instances(self.hash, PEER, "BTC", ledger)),
                    [(SCRIPT, MAINNET, "BTC")])
                [contract] = self.sql.get_peer_payment_contracts(PEER)
                self.assertEqual(contract["ledger_tag"], MAINNET)

    def test_two_networks_with_one_tag_are_two_rows(self):
        for name, rate in ((MAINNET, 7), (TESTNET, 9)):
            ledger = _ledger(name)
            ledger.tags[:] = ["bitcoin"]
            self.store(with_bibliography(celaut.Payment(contract=_contract(ledger))), rate)
        self.assertEqual(len(self.rows()), 2)
        for name, rate in ((MAINNET, 7), (TESTNET, 9)):
            ledger = _ledger(name)
            ledger.tags[:] = ["bitcoin"]
            self.assertEqual(self.sql.get_peer_contract_rate(PEER, self.hash, ledger), rate)
            self.assertEqual(
                [tag for _, tag, _ in self.sql.get_peer_contract_instances(
                    self.hash, PEER, "BTC", ledger)], [name])

    def test_a_ledger_with_no_formal_has_no_row(self):
        ledger = _named(MAINNET)
        for name, message in _payments(_contract(ledger)):
            with self.subTest(form=name):
                self.store(message)
                self.assertEqual(self.rows(), [])
        self.assertIsNone(self.sql.get_peer_contract_rate(PEER, self.hash, ledger))

    def test_no_ledger_has_no_rate(self):
        self.store(with_bibliography(celaut.Payment(contract=_contract(_ledger(MAINNET)))))
        self.assertIsNone(self.sql.get_peer_contract_rate(PEER, self.hash, None))

    def test_a_bibliography_that_breaks_a_rule_gives_no_row(self):
        from tests.bibliography_helper import broken
        message = with_bibliography(celaut.Payment(contract=_contract(_ledger(MAINNET))))
        for name, bad in broken(message):
            with self.subTest(name):
                bad.contract.protocol.CopyFrom(descriptor_of("payment.kind=x"))
                self.store(bad)
                self.assertEqual(self.rows(), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerRateTests(_Database):
    """The rates of two nodes that this node uses together (``matching_payment_systems``)."""

    def _match(self, ours):
        own = [celaut.ContractRate(contract=_contract(ours), mu_per_unit=to_amount(5))]
        with mock.patch.object(ledgers, "local_payment_methods", return_value=own):
            return [(system.ledger_tag, system.peer_mu_per_unit)
                    for system in mu_conversion.matching_payment_systems(
                        PEER, connection=self.sql)]

    def test_the_formals_select_the_rate(self):
        for ours in (_ledger(MAINNET), without_labels(_ledger(MAINNET))):
            for rate, (name, message) in enumerate(_payments(_contract(_ledger(MAINNET))), 1):
                with self.subTest(form=name):
                    self.store(message, rate)
                    self.assertEqual(self._match(ours), [(MAINNET, rate)])

    def test_two_networks_with_one_tag_do_not_share_a_rate(self):
        for name, rate in ((MAINNET, 7), (TESTNET, 9)):
            ledger = _ledger(name)
            ledger.tags[:] = ["bitcoin"]
            self.store(with_bibliography(celaut.Payment(contract=_contract(ledger))), rate)
        for name, rate in ((MAINNET, 7), (TESTNET, 9)):
            ours = _ledger(name)
            ours.tags[:] = ["bitcoin"]
            self.assertEqual(self._match(ours), [(name, rate)])

    def test_the_right_tag_has_no_rate(self):
        for reason, ledger in _bad_ledgers():
            self.store(with_bibliography(celaut.Payment(contract=_contract(ledger))), 9)
            with self.subTest(reason=reason):
                with self.assertRaises(ValueError):
                    self._match(_ledger(MAINNET))
                with self.assertRaises(ValueError):
                    self._match(_named(MAINNET))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerPaymentTests(_Database):
    """The ledger of a payment, for the node that gets it and for the node that pays."""

    def setUp(self):
        super().setUp()
        self.protocol = ledger_descriptors.bitcoin_payment_protocol()
        self.hash = protocol_hash(self.protocol)
        self.key = registry.MethodKey(MAINNET, self.hash, "BTC")

    def _validated(self, message):
        """If the node accepts ``message``, through ``Payable`` until the validator."""
        self.sql.add_client(client_id="c", balance_mu=0, last_usage=None)
        message.deposit_token = self.sql.add_deposit_token(account_id="c", status="pending")
        message.amount.CopyFrom(to_amount(5))
        asked = []
        envs = SimpleNamespace(payment_process_validators=lambda: {
            self.key: lambda amount, token, ledger, script, xattrs: asked.append(ledger) or True})
        with mock.patch.object(gateway, "parse_with_client_skipping", side_effect=parsed(message)), \
                mock.patch.object(gateway, "require_caller"), \
                mock.patch.object(payment_process, "_payment_envs", return_value=envs), \
                mock.patch.object(payment_process, "_donation_accrual"):
            try:
                list(gateway.Gateway.Payable(mock.MagicMock(), iter(()), mock.MagicMock()))
            except Exception as refused:
                self.assertIn("payment not valid", str(refused))
        balance = self.sql.get_client_balance("c")[0]
        self.connection.execute("DELETE FROM clients")
        return asked, balance

    def test_a_payment_is_validated_on_the_ledger_of_its_formal(self):
        for name, message in _payments(_contract(_ledger(MAINNET))):
            with self.subTest(form=name):
                self.assertEqual(self._validated(message), ([MAINNET], 5))

    def test_a_payment_with_the_right_tag_is_refused(self):
        for reason, ledger in _bad_ledgers():
            for name, message in _payments(_contract(ledger)):
                message.contract.ledger.tags[:] = [MAINNET]
                with self.subTest(reason=reason, form=name):
                    self.assertEqual(self._validated(message), ([], 0))

    def _paid(self, ledger_tag=MAINNET):
        """The scripts that this node pays to the peer, for a plan on ``ledger_tag``."""
        paid = []
        key = registry.MethodKey(ledger_tag, self.hash, "BTC")
        envs = SimpleNamespace(
            available_payment_process=lambda: {
                key: lambda amount, deposit_token, ledger, script: paid.append(script)},
            check_sender_balances=dict)
        plan = payment_process.SettlementPlan(
            contract_hash=self.hash, ledger_tag=ledger_tag, asset="BTC", amount=5, peer_amount=5)
        with mock.patch.object(payment_process, "_payment_envs", return_value=envs), \
                mock.patch.object(payment_process, "ledger_balancer",
                                  side_effect=lambda ledger_generator: ledger_generator), \
                mock.patch.object(payment_process, "_reputation_interface"), \
                mock.patch.object(payment_process, "auxiliar_script_reputation", {}), \
                mock.patch.object(payment_process, "__obtain_deposit_token", create=True,
                                  return_value="t") as self.token_of_the_peer, \
                mock.patch.object(payment_process, "__attempt_payment_communication",
                                  create=True, return_value=True):
            getattr(payment_process, "__peer_payment_process")(peer_id=PEER, plans=[plan])
        return paid

    def test_the_node_pays_only_the_row_with_its_formal(self):
        for name, script in ((TESTNET, b"\x00\x14" + b"\x01" * 20), (MAINNET, SCRIPT)):
            ledger = _ledger(name)
            ledger.tags[:] = [MAINNET]
            self.store(with_bibliography(celaut.Payment(contract=_contract(ledger, script))))
        self.assertEqual(self._paid(), [SCRIPT])

    def test_a_peer_with_an_unknown_ledger_is_not_paid(self):
        for reason, ledger in _bad_ledgers():
            self.store(with_bibliography(celaut.Payment(contract=_contract(ledger))))
            with self.subTest(reason=reason):
                self.assertEqual(self._paid(), [])

    def test_a_plan_on_a_ledger_that_this_node_does_not_have_pays_nothing(self):
        for name in (TESTNET, "bitcoin", "dogecoin", ""):
            self.store(with_bibliography(celaut.Payment(contract=_contract(_ledger(TESTNET)))))
            with self.subTest(name=name):
                self.assertEqual(self._paid(name), [])
                self.token_of_the_peer.assert_not_called()

    def _declared(self, message):
        """If ``payee.declared_contract`` finds the contract of ``message``."""
        peer = celaut.Peer(payment_contracts=[celaut.ContractRate(contract=message.contract)])
        stored = SimpleNamespace(get_peer_advertisement=lambda peer_id: b"")
        with mock.patch.object(peer_gossip, "peer_of_advertisement", return_value=peer), \
                mock.patch.object(peer_gossip, "bibliography_of",
                                  return_value=list(message.bibliography)):
            return payee.declared_contract(PEER, MAINNET, self.hash, connection=stored)

    def test_the_payer_finds_the_contract_of_the_payee_by_the_formal(self):
        for name, message in _payments(_contract(_ledger(MAINNET))):
            with self.subTest(form=name):
                self.assertEqual(self._declared(message), message.contract)

    def test_the_payer_does_not_use_a_contract_with_only_the_right_tag(self):
        for reason, ledger in _bad_ledgers():
            for name, message in _payments(_contract(ledger)):
                message.contract.ledger.tags[:] = [MAINNET]
                with self.subTest(reason=reason, form=name):
                    self.assertIsNone(self._declared(message))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerReportTests(unittest.TestCase):
    """The status that ``nodo protocol`` gives for the ledger and the protocol of a peer."""

    def _status(self, message):
        peer = celaut.Peer(payment_contracts=[celaut.ContractRate(contract=message.contract)])
        return [entry["status"] for entry in protocol._compare_ledgers(
            peer, list(message.bibliography))]

    def test_the_formals_give_a_match(self):
        for name, message in _payments(_contract(_ledger(MAINNET))):
            with self.subTest(form=name):
                self.assertEqual(self._status(message), ["match", "match"])

    def test_the_right_tag_gives_no_match(self):
        for reason, ledger in _bad_ledgers():
            for name, message in _payments(_contract(ledger)):
                for tags, status in (([MAINNET], "differs"), ([], "unknown")):
                    message.contract.ledger.tags[:] = tags
                    with self.subTest(reason=reason, form=name, tags=tags):
                        self.assertEqual(self._status(message)[0], status)

    def test_the_protocol_must_be_the_one_of_the_ledger(self):
        ergo = ledger_descriptors.ergo_payment_protocol()
        for name, message in _payments(_contract(_ledger(MAINNET), protocol=ergo)):
            with self.subTest(form=name):
                self.assertNotEqual(self._status(message)[1], "match")


@contextlib.contextmanager
def _simulated_method(real, label=lambda message: message):
    """The simulated contract as the only payment method. With ``real``, the node announces
    it and accepts it, as it does for a contract on a chain: only a test can do that."""
    contract = SimpleNamespace(**{name: getattr(simulator, name) for name in dir(simulator)
                                  if not name.startswith("_")})
    contract.mu_per_base_unit = lambda: 2
    contract.ledger = lambda: label(simulator.ledger())
    contract.protocol = lambda: label(simulator.protocol())
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(
            registry, "contracts", return_value={contract.CONTRACT_HASH: contract}))
        if real:
            contract.is_demo = False
            stack.enter_context(mock.patch.object(
                ledger_descriptors, "_PAYMENT_LEDGERS", {simulator.LEDGER: contract.ledger}))
            stack.enter_context(mock.patch.object(
                ledger_descriptors, "_PAYMENT_PROTOCOLS",
                {simulator.LEDGER: contract.protocol}))
        yield contract


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SimulatedLedgerTests(_Database):
    """The ledger of the simulator has a formal, and this does not make it a real ledger."""

    def _simulated(self):
        return _contract(simulator.ledger(), asset="", protocol=simulator.protocol())

    def test_the_ledger_comes_from_its_file(self):
        self.assertEqual(simulator.ledger(), _ledger("simulated"))
        self.assertTrue(ledger_descriptors.ledger_key(simulator.ledger()))

    def test_the_node_does_not_use_it_with_a_peer(self):
        self.assertNotIn(simulator.ledger(), ledger_descriptors.payment_ledgers())
        self.assertIsNone(ledger_descriptors.payment_ledger(simulator.LEDGER))
        for name, message in _payments(self._simulated()):
            with self.subTest(form=name):
                self.assertFalse(manager._accept_contract(
                    message.contract, PEER, message.bibliography))
                self.assertIsNone(payment_process._ledger_tag(
                    message.contract.ledger, message.bibliography))

    def test_the_node_does_not_announce_it(self):
        self.sql.add_contract(self._simulated())
        with _simulated_method(real=False):
            self.assertEqual(list(ledgers.local_payment_methods()), [])

    def test_a_contract_that_declares_no_ledger_is_not_announced(self):
        self.sql.add_contract(self._simulated())
        with _simulated_method(real=True) as contract:
            self.assertEqual(len(list(ledgers.local_payment_methods())), 1)
            contract.ledger = lambda: None
            self.assertEqual(list(ledgers.local_payment_methods()), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PaymentWithNoLabelsTests(_Database):
    """One payment, from the announcement of the payee to the balance of the payer. No
    descriptor has the right tag: not in the messages, and not in the files of the node.

    The two nodes are this process, with one database. The simulator is the contract, and it
    is enabled only here."""

    CLIENT = "client-of-the-payer"

    def _announcement(self, form):
        """The ``Signed`` ``Peer`` of the payee, with the labels and the order of ``form``."""
        from mnemonic import Mnemonic
        from src.identity import signed

        public, key = node_identity._cached_keypair(Mnemonic("english").generate(strength=128))
        body = signed.body_for(
            celaut.Peer(ts=100, payment_contracts=ledgers.local_payment_methods()),
            bytes.fromhex(public))
        peer = celaut.Peer.FromString(body.content)
        # A ``Service`` holds the descriptors and the bibliography while the form changes.
        carrier = form(celaut.Service(
            api=celaut.Service.Api(
                slot=[celaut.Service.Api.Slot(protocol=[
                    celaut.Layer(protocol=body.context), celaut.Layer(protocol=body.scheme)])],
                payment_contracts=peer.payment_contracts),
            bibliography=body.bibliography))
        context, scheme = carrier.api.slot[0].protocol
        body.context.CopyFrom(context.protocol)
        body.scheme.CopyFrom(scheme.protocol)
        body.content = celaut.Peer(
            ts=100, payment_contracts=carrier.api.payment_contracts).SerializeToString()
        del body.bibliography[:]
        body.bibliography.extend(carrier.bibliography)
        data = body.SerializeToString()
        return public, celaut.Signed(body=data, signature=key.sign(data))

    def _pay(self, label, form):
        """``(paid, balance of the client at the payee, balance that the payer stores)``."""
        for table in ("contract_instance", "peer", "clients", "deposit_tokens", "payments"):
            self.connection.execute(f"DELETE FROM {table}")
        with _simulated_method(real=True, label=label) as contract:
            own = _contract(contract.ledger(), asset="", protocol=contract.protocol())
            self.sql.add_contract(own)
            peer_id, announcement = self._announcement(form)
            self.assertEqual(manager.add_peer_instance(announcement), peer_id)
            self.sql.add_client(client_id=self.CLIENT, balance_mu=0, last_usage=None)

            def payable(channel, payment, client_id):
                with mock.patch.object(gateway, "parse_with_client_skipping",
                                       side_effect=parsed(form(payment), client_id)):
                    list(gateway.Gateway.Payable(mock.MagicMock(), iter(()), mock.MagicMock()))

            def deposit_token(channel, client_id):
                return celaut.TokenMessage(
                    token=payment_process.generate_deposit_token(account_id=client_id))

            with mock.patch.object(manager, "get_client_id_on_other_peer",
                                   return_value=self.CLIENT), \
                    mock.patch.object(gateway, "require_caller"), \
                    mock.patch.object(payment_process, "peer_channel"), \
                    mock.patch.object(payment_process, "COMMUNICATION_ATTEMPTS", 1), \
                    mock.patch.object(payment_process, "_reputation_interface"), \
                    mock.patch.object(payment_process, "_donation_accrual"), \
                    mock.patch.object(payment_process, "ledger_balancer",
                                      side_effect=lambda ledger_generator: ledger_generator), \
                    mock.patch.object(payment_process.BeeClient, "generate_deposit_token",
                                      side_effect=deposit_token), \
                    mock.patch.object(payment_process.BeeClient, "payable", side_effect=payable):
                paid = payment_process.increase_deposit_on_peer(peer_id, 1000)
        stored = self.connection.execute(
            "SELECT balance_mu FROM peer WHERE id = ?", (peer_id,)).fetchone()
        return paid, self.sql.get_client_balance(self.CLIENT)[0], int(stored["balance_mu"])

    def test_the_payment_reaches_the_balance_with_no_tag(self):
        forms = {
            "own labels": lambda message: message,
            "no labels": without_labels,
            "false labels": with_false_labels,
            "no labels, other order": lambda m: reversed_bibliography(without_labels(m)),
        }
        for own in (without_labels, with_false_labels):
            for name, form in forms.items():
                with self.subTest(files=own.__name__, form=name):
                    self.assertEqual(self._pay(own, form), (True, 1000, 1000))
                    payments = self.connection.execute(
                        "SELECT direction, status, ledger FROM payments ORDER BY direction")
                    self.assertEqual([tuple(row) for row in payments],
                                     [("in", "accepted", "simulated"),
                                      ("out", "communicated", "simulated")])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MessageWithNoLabelsTests(unittest.TestCase):
    """The messages of a peer with no tag and no prose, in any descriptor and in any entry of
    the bibliography: each decision gives the same result as with them."""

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
        self.service.api.payment_contracts.add().contract.CopyFrom(_contract(_ledger(MAINNET)))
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

    @staticmethod
    def _contracts(rates, bibliography):
        """What the node reads in each payment contract: the ledger, the key of the ledger in
        the database, the payment protocol, and if the node registers the contract."""
        return [(payment_process._ledger_tag(rate.contract.ledger, bibliography),
                 ledger_descriptors.ledger_name(
                     ledger_descriptors.ledger_key(rate.contract.ledger, bibliography)),
                 protocol_hash(rate.contract.protocol, bibliography),
                 manager._accept_contract(rate.contract, PEER, bibliography)) for rate in rates]

    @property
    def CONTRACTS(self):
        hash_ = protocol_hash(ledger_descriptors.bitcoin_payment_protocol())
        return [(MAINNET, MAINNET, hash_, True)]

    def test_a_payment(self):
        contract = _contract(_ledger(MAINNET))
        self.check(payment_process.payment_message("token", 5, contract), {
            "the bibliography": (payment_process.payment_bibliography_error, None),
            "the contract": (lambda m: self._contracts([m], m.bibliography), self.CONTRACTS),
            "the protocol": (lambda m: sha3_256(contract_protocol_id(
                m.contract, m.bibliography)).hexdigest(), self.CONTRACTS[0][2]),
            "the amount": (lambda m: from_amount(m.amount), 5),
        })

    def test_a_service(self):
        own = with_bibliography(celaut.Service(network=self.service.network))
        self.check(with_bibliography(self.service), {
            "the gateway": (rootfs.service_uses_gateway, True),
            "the architecture": (architecture_match.canonical_of_service, "linux/arm64"),
            "the slots": (lambda s: self._api(s.api, s.bibliography), self.SLOTS),
            "the payment contracts": (
                lambda s: self._contracts(s.api.payment_contracts, s.bibliography),
                self.CONTRACTS),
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
            "the payment contracts": (
                lambda m: self._contracts(m.instance.api.payment_contracts, m.bibliography),
                self.CONTRACTS),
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
            carrier = celaut.Service(api=celaut.Service.Api(
                slot=[celaut.Service.Api.Slot(port=1, protocol=peer.uri[0].protocol)],
                payment_contracts=self.service.api.payment_contracts))
            for name, form in _forms(with_bibliography(carrier)):
                sent = celaut.Peer(
                    uri=[celaut.Uri(ip=ip, port=8080, protocol=form.api.slot[0].protocol)],
                    payment_contracts=form.api.payment_contracts)
                with self.subTest(form=name, transport=tag):
                    self.assertTrue(transport_stack.speaks_our_transport_stack(
                        sent.uri[0], form.bibliography))
                    self.assertEqual(stored(sent, form.bibliography), [tag])
                    self.assertEqual(
                        self._contracts(sent.payment_contracts, form.bibliography),
                        self.CONTRACTS)
                    self.assertEqual(
                        [entry["status"] for entry in protocol._compare_ledgers(
                            sent, form.bibliography)], ["match", "match"])


if __name__ == "__main__":
    unittest.main()
