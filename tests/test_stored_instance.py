"""The instances of the database hold their bibliography, by reference (#784).

``local_instances.serialized_instance`` and ``delegated_instances.serialized_instance`` hold a
``ServiceInstance`` with only ``instance`` and ``bibliography``. A row does not hold the
documents. Each reader uses the bibliography of the row.
"""
import os
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from src.database import migrate  # noqa: E402
from src.database.sql_connection import SQLConnection  # noqa: E402
from src.manager import manager, networks  # noqa: E402
from src.tunneling import delegated_endpoints, rpc_tunnel  # noqa: E402
from src.utils import descriptor_file, descriptor_store, policies  # noqa: E402
from tests import network_fixtures  # noqa: E402
from tests.bibliography_helper import reversed_bibliography, with_bibliography  # noqa: E402
from tests.test_bibliography_messages import service_with_api  # noqa: E402
from tests.test_descriptor_store import _Store  # noqa: E402

IP, PORT = "127.0.0.1", 45123


def definition(foreign=True, transport=None):
    """The definition of an instance whose bibliography is not in the order of this node. With
    ``foreign``, one entry is not a file of the contract."""
    service = service_with_api(foreign)
    slot, = service.api.slot
    if transport:
        slot, = with_bibliography(service := celaut.Service(api=celaut.Service.Api(
            slot=[network_fixtures.slot(5000, transport)]))).api.slot
    stored = celaut.ServiceInstance(
        instance=celaut.Instance(api=celaut.Service.Api(slot=[slot]), uri_slot=[
            celaut.Instance.Uri_Slot(internal_port=5000, uri=[celaut.Uri(ip=IP, port=PORT)])]),
        bibliography=service.bibliography)
    descriptor_file.validate(stored)
    return stored


class _Database(_Store):

    def setUp(self):
        super().setUp()
        self.sc = SQLConnection()
        original = SQLConnection._connection
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        migrate.create_tables(self.connection.cursor())
        self.connection.commit()
        SQLConnection._connection = self.connection
        self.addCleanup(self.connection.close)
        self.addCleanup(setattr, SQLConnection, "_connection", original)

    def add_local(self, token="local", serialized=None, father="father"):
        self.sc.add_local_instance(
            father_id=father, container_ip=IP, container_id=token, name=token, balance_mu=0,
            serialized_instance=serialized, service_id="service", virtualizer="ch",
            disk_space=0, envs="{}")

    def add_delegated(self, serialized, father="father"):
        self.sc.add_delegated_instance(
            father_id=father, alias="alias", external_token="token", peer_id="peer",
            serialized_instance=serialized, service_id="service")


def expanded(stored):
    return descriptor_store.expand(stored, celaut.ServiceInstance)


class RowTests(_Database):

    def test_a_stored_instance_is_read_back_equal_and_the_row_has_no_document(self):
        for foreign in (False, True):
            data = definition(foreign).SerializeToString()
            self.add_local(f"at-insert-{foreign}", data)
            self.add_local(f"later-{foreign}")
            self.assertTrue(self.sc.set_local_instance_definition(f"later-{foreign}", data))
            for token in (f"at-insert-{foreign}", f"later-{foreign}"):
                self.assertEqual(expanded(self.sc.get_internal_instance(token)), data)
        self.add_delegated(data)
        self.assertEqual(expanded(self.sc.get_delegated_instance("token")), data)
        rows = [r[0] for table in ("local_instances", "delegated_instances")
                for r in self.connection.execute(f"SELECT serialized_instance FROM {table}")]
        self.assertEqual(len(rows), 5)
        for row in rows:
            self.assertLess(len(row), len(data) // 10)
            for entry in celaut.ServiceInstance.FromString(row).bibliography:
                # A stub: the mark and the key are the only texts.
                mark, key = [p.text for p in entry.parts if p.WhichOneof("part") == "text"]
                self.assertEqual(mark, b"")
                self.assertRegex(key, rb"^[0-9a-f]{64}$")

    def test_the_garbage_collection_keeps_the_descriptors_of_the_two_tables(self):
        for table, add in (("local_instances", self.add_local),
                           ("delegated_instances", self.add_delegated)):
            with self.subTest(table):
                self.connection.execute("DELETE FROM local_instances")
                add(serialized=definition().SerializeToString())
                files = set(os.listdir(self.directory))
                self.assertTrue(files)
                self.assertLessEqual(files, self.sc.descriptor_references())

    def test_an_instance_with_no_definition_reads_as_none(self):
        self.add_local()
        self.assertIsNone(self.sc.get_internal_instance("local"))

    def test_the_list_of_the_delegated_instances_does_not_hold_the_instance(self):
        self.add_delegated(definition().SerializeToString())
        self.assertNotIn("serialized_instance", self.sc.get_delegated_instances()[0])

    def test_the_table_of_the_addresses_has_no_stack(self):
        columns = {r["name"] for r in self.connection.execute("PRAGMA table_info(uri)")}
        self.assertNotIn("protocol_stack", columns)
        self.sc.add_peer_uri(celaut.Uri(ip=IP, port=1), "peer", "tcp")
        self.assertEqual(self.connection.execute("SELECT transport FROM uri").fetchone()[0], "tcp")


class ReaderTests(_Database):
    """Each reader gives the same result for two orders of the bibliography."""

    def stored_in_two_orders(self, **kwargs):
        stored = definition(**kwargs)
        return [m.SerializeToString() for m in (stored, reversed_bibliography(stored))]

    def test_the_tunnel_reads_the_transport_and_the_policies(self):
        self.add_local()
        for data in self.stored_in_two_orders():
            self.sc.set_local_instance_definition("local", data)
            self.assertEqual(rpc_tunnel._resolve_target("local", "5000"),
                             (IP, 5000, rpc_tunnel.TransportProtocol.TCP))
            stored = descriptor_store.stored_instance(self.sc.get_internal_instance("local"))
            self.assertEqual(rpc_tunnel._slot_settings(stored, 5000).wake, policies.WAKE_ON_TUNNEL)
            self.assertEqual(self.sc.find_instance_by_uri(IP, PORT), ("local", 5000))

    def test_the_firewall_of_the_father_is_closed_when_the_instance_stops(self):
        self.add_local("father", father="client")
        for i, data in enumerate(self.stored_in_two_orders(transport="udp")):
            self.add_local(f"child-{i}", data)
            with patch.object(manager, "kill", return_value=True), \
                    patch.object(manager.dead_instances, "write_death_record"), \
                    patch.object(manager, "remove_firewall_rule", return_value=True) as remove:
                manager.stop_instance(f"child-{i}", reason="father_stop")
            remove.assert_called_once_with(
                vmachine_id="father", ip=IP, port=PORT, protocol=manager.TransportProtocol.UDP)

    def test_a_restart_opens_the_endpoints_again(self):
        for data in self.stored_in_two_orders():
            self.connection.execute("DELETE FROM delegated_instances")
            self.add_delegated(data)
            with patch.object(delegated_endpoints.utils, "generate_uris_by_peer_id",
                              return_value=iter(["peer:1"])), \
                    patch.object(delegated_endpoints, "_open_endpoint", side_effect=lambda **k:
                                 SimpleNamespace(local_port=PORT, close=lambda: None)) as opened:
                self.assertEqual(delegated_endpoints.restore(), 1)
            self.addCleanup(delegated_endpoints.close, token="token")
            self.assertEqual(opened.call_args.kwargs["transport"].value, "tcp")

    def test_a_member_of_a_network_keeps_the_descriptors_of_its_contracts(self):
        """The contract of a payment names a descriptor that is not a file of this node."""
        network = network_fixtures.network("db")
        spec = with_bibliography(celaut.Service(
            api=celaut.Service.Api(slot=[network_fixtures.slot(5000)]), network=[network]))
        stored = celaut.ServiceInstance(instance=celaut.Instance(uri_slot=[
            celaut.Instance.Uri_Slot(internal_port=5000, uri=[celaut.Uri(ip=IP, port=PORT)])]))
        protocol = stored.instance.api.payment_contracts.add().contract.protocol
        protocol.parts.add().ref = 0
        stored.bibliography.add().parts.add().text = b"another ledger"
        self.add_local(serialized=stored.SerializeToString())
        extras = []
        with patch.object(networks, "load_service_outline", return_value=spec):
            (_, member), = networks.local_network_instances(network, extras=extras)
        ours, = descriptor_file.descriptor_places(
            celaut.Service.Api(payment_contracts=member.api.payment_contracts))
        self.assertTrue(descriptor_file.equal(
            ours, descriptor_file.catalog_view(extras=extras), protocol, stored.bibliography))


if __name__ == "__main__":
    unittest.main()
