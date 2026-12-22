"""``nodo succession`` (#730): list what this node holds, and publish a succession."""
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from mnemonic import Mnemonic
    from protos import celaut_pb2 as celaut
    from protos import succession_pb2
    from src.commands import succession as command
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.identity import node_identity, schemes, succession as succession_mod
    from src.utils.config import ConfigManager
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MNEMONIC = None if IMPORT_ERROR else Mnemonic("english").generate(128)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SuccessionCommandTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-succession-", suffix=".db")
        os.close(handle)
        self.addCleanup(os.remove, self.path)
        self.storage = tempfile.mkdtemp(prefix="nodo-succession-")
        self.addCleanup(shutil.rmtree, self.storage, True)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        create_tables(self.connection.cursor())
        self.connection.commit()
        self.addCleanup(self.connection.close)
        for patcher in (
            mock.patch.object(SQLConnection, "_connection", self.connection),
            mock.patch.object(ConfigManager, "get", side_effect=self._config),
            mock.patch.object(node_identity, "get_identity_mnemonic", return_value=MNEMONIC),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self._real_get = ConfigManager.get

    def _config(self, key, default=None):
        return {"DATABASE_FILE": self.path, "STORAGE": self.storage}.get(key, default)

    def _run(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            ok = command.succession(list(argv))
        return ok, out.getvalue()

    def _json(self, *argv):
        ok, text = self._run(*argv, "--json")
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 1, text)
        return ok, json.loads(lines[0])

    def _publish(self, *argv, peers=()):
        with mock.patch.object(command, "_give_to_peers", return_value=list(peers)):
            return self._json("publish", *argv)

    def test_list_is_empty_on_a_node_that_holds_none(self):
        ok, doc = self._json("list")
        self.assertTrue(ok)
        self.assertEqual(doc["successions"], [])
        self.assertEqual(self._run()[1].strip(), "successions (0)\nconflicts (0)")

    def test_publish_keeps_a_succession_that_verifies_and_gives_it_to_the_peers(self):
        peers = [{"peer_id": "p1", "accepted": True, "reason": ""},
                 {"peer_id": "p2", "accepted": False, "reason": "no client on the peer"}]
        ok, doc = self._publish("--from", "ed25519", "--to", "ml-dsa-87", peers=peers)
        self.assertTrue(ok, doc)
        self.assertEqual(doc["kept"], "new")
        self.assertEqual(doc["peers"], peers)
        row = SQLConnection().get_succession(doc["old_id"])
        self.assertEqual(row["new_id"], doc["new_id"])
        held = succession_pb2.Succession(
            by_old=celaut.Signed.FromString(bytes(row["by_old"])),
            by_new=celaut.Signed.FromString(bytes(row["by_new"])))
        opened, why = succession_mod.check(held)
        self.assertIsNone(why)
        self.assertEqual(succession_mod.scheme_ids(opened), ("ed25519", "ml-dsa-87"))

    def test_the_keys_come_from_the_words_of_the_identity(self):
        _, doc = self._publish("--from", "ed25519", "--to", "ml-dsa-87")
        self.assertEqual(doc["old_id"], node_identity._keypair(MNEMONIC, "ed25519")[0])
        self.assertEqual(doc["new_id"], node_identity._keypair(MNEMONIC, "ml-dsa-87")[0])

    def test_the_old_key_can_come_from_other_words(self):
        other = Mnemonic("english").generate(128)
        _, doc = self._publish("--from", "ed25519", "--to", "ed25519", "--old-mnemonic", other)
        self.assertEqual(doc["old_id"], node_identity._keypair(other, "ed25519")[0])
        self.assertEqual(doc["new_id"], node_identity._keypair(MNEMONIC, "ed25519")[0])

    def test_a_higher_sequence_updates_it_and_the_same_one_changes_nothing(self):
        self._publish("--from", "ed25519", "--to", "ml-dsa-87")
        _, same = self._publish("--from", "ed25519", "--to", "ml-dsa-87")
        _, newer = self._publish("--from", "ed25519", "--to", "ml-dsa-87", "--sequence", "2",
                                 "--not-before", "50")
        self.assertEqual((same["kept"], newer["kept"]), ("same", "updated"))
        row = SQLConnection().get_succession(newer["old_id"])
        self.assertEqual((row["sequence"], row["not_before"]), (2, 50))

    def test_another_successor_of_the_same_identity_is_refused(self):
        other = Mnemonic("english").generate(128)
        self._publish("--from", "ed25519", "--to", "ml-dsa-87")
        with mock.patch.object(node_identity, "get_identity_mnemonic", return_value=other):
            ok, doc = self._publish("--from", "ed25519", "--to", "ed25519",
                                    "--old-mnemonic", MNEMONIC)
        self.assertFalse(ok)
        self.assertIn("another succession", doc["error"])

    def test_list_shows_what_publish_kept(self):
        _, made = self._publish("--from", "ed25519", "--to", "ml-dsa-87", "--sequence", "4")
        _, doc = self._json("list")
        self.assertEqual(len(doc["successions"]), 1)
        record = doc["successions"][0]
        self.assertEqual((record["old_id"], record["new_id"], record["sequence"]),
                         (made["old_id"], made["new_id"], 4))
        self.assertIn("->", self._run("list")[1])

    def test_bad_arguments_are_refused_and_nothing_is_kept(self):
        for argv in (("publish",),
                     ("publish", "--from", "ed25519"),
                     ("publish", "--from", "ed25519", "--to", "rsa"),
                     ("publish", "--from", "ed25519", "--to", "ml-dsa-87", "--sequence", "x"),
                     ("publish", "--from", "ed25519", "--to", "ml-dsa-87", "--sequence", "-1"),
                     ("publish", "--from", "ed25519", "--to")):
            with self.subTest(argv):
                ok, doc = self._json(*argv)
                self.assertFalse(ok)
                self.assertIn("error", doc)
        self.assertEqual(SQLConnection().count_successions(), 0)

    def test_an_unknown_subcommand_prints_the_usage(self):
        ok, text = self._run("remove")
        self.assertFalse(ok)
        self.assertIn("Usage: nodo succession", text)


if __name__ == "__main__":
    unittest.main()
