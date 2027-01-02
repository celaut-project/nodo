"""The key of a descriptor in the claims is its local hash (#791)."""
import io
import json
import sqlite3
import unittest
from contextlib import redirect_stdout

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2 as celaut
    from src.commands import claims as command
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.identity import transport_stack as ts
    from src.manager import networks
    from src.utils import descriptor_claims as dc
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

FOLDER = "protocols/address/"


def _protocols():
    return [rel for rel in descriptor_file.files(descriptor_file.ROOT)
            if rel.startswith(FOLDER)]


def _packed(rel):
    """A service with one slot that speaks the protocol of the file ``rel``, with the
    bibliography that a packer writes."""
    layer = celaut.Layer(protocol=descriptor_file.load_message(rel))
    service = celaut.Service(api=celaut.Service.Api(
        slot=[celaut.Service.Api.Slot(port=1, protocol=[layer])]))
    service.bibliography.extend(descriptor_file.message_bibliography([service]))
    return service


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class KeyTests(unittest.TestCase):
    def test_the_key_of_a_slot_is_the_key_of_the_file_for_each_protocol(self):
        rels = _protocols()
        self.assertGreater(len(rels), 7)
        for rel in rels:
            with self.subTest(rel=rel):
                service = _packed(rel)
                self.assertEqual(
                    ts._claim_key(service.api.slot[0].protocol[0].protocol, service.bibliography),
                    descriptor_file.file_hash(rel))

    def test_a_slot_answers_the_same_in_catalog_form_and_in_a_packed_service(self):
        tcp, udp = FOLDER + "tcp.descriptor", FOLDER + "udp.descriptor"
        service = _packed(tcp)
        in_catalog = celaut.Service.Api.Slot(
            port=1, protocol=[celaut.Layer(protocol=descriptor_file.load_message(tcp))])
        network = celaut.Service.Network(
            protocol=[celaut.Layer(protocol=descriptor_file.load_message(udp))])

        def exposes():
            return (networks._slot_exposes(in_catalog, network),
                    networks._slot_exposes(service.api.slot[0], network, service.bibliography))

        claim = {"remote_id": descriptor_file.file_hash(udp),
                 "local_id": descriptor_file.file_hash(tcp), "kind": dc.EQUAL}
        for table, expected in (({}, False), ({claim["remote_id"]: [claim]}, True)):
            original = dc.cached_claims
            dc.cached_claims = lambda table=table: table
            try:
                self.assertEqual(exposes(), (expected, expected))
            finally:
                dc.cached_claims = original


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        with redirect_stdout(io.StringIO()):
            create_tables(self.connection.cursor())
        original = SQLConnection._connection
        SQLConnection._connection = self.connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.addCleanup(self.connection.close)
        self.addCleanup(dc.forget_cached_claims)
        self.sql = SQLConnection()

    def test_a_database_with_claims_of_ids_is_emptied(self):
        old = ("aa:bb", "cc:dd", "equal")
        new = ("a" * 64, "b" * 64, "equal")
        for claim in (old, new):
            self.sql.insert_descriptor_claim(*claim, dc.ROOT)
            self.sql.put_descriptor_claim_source(*claim, dc.OPERATOR)
        self.sql.put_descriptor_claim_basis(old, old)
        with redirect_stdout(io.StringIO()):
            create_tables(self.connection.cursor())
        self.assertEqual([r["remote_id"] for r in self.sql.list_descriptor_claims()], [new[0]])
        self.assertEqual(
            [r["remote_id"] for r in self.sql.list_descriptor_claim_sources()], [new[0]])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])

    def test_the_command_takes_the_name_or_the_id_of_a_file(self):
        udp = FOLDER + "udp.descriptor"
        for remote, name in (("a" * 64, FOLDER + "udp"), ("b" * 64, descriptor_file.file_id(udp))):
            out = io.StringIO()
            with redirect_stdout(out):
                ok = command.claims(["accept", remote, name, "--kind", "equal", "--json"])
            self.assertTrue(ok, out.getvalue())
            claim = json.loads(out.getvalue())["claim"]
            self.assertEqual((claim["remote_id"], claim["local_id"]),
                             (remote, descriptor_file.file_hash(udp)))

    def test_the_command_does_not_make_two_files_equal(self):
        out = io.StringIO()
        with redirect_stdout(out):
            ok = command.claims(["accept", FOLDER + "tcp", FOLDER + "udp", "--kind", "equal"])
        self.assertFalse(ok)
        self.assertEqual(self.sql.list_descriptor_claims(), [])

    def test_the_command_refuses_a_name_that_is_no_file(self):
        for name in ("protocols/address/none", "../../README", "aa" * 32 + ":" + "bb" * 32):
            out = io.StringIO()
            with redirect_stdout(out):
                ok = command.claims(["accept", name, "b" * 64, "--kind", "equal"])
            self.assertFalse(ok, name)
        self.assertEqual(self.sql.list_descriptor_claims(), [])


if __name__ == "__main__":
    unittest.main()
