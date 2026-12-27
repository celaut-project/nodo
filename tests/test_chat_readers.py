"""The chat readers and ``descriptor_references`` do not hold all the descriptor texts of a
conversation at one time: each signature has its bibliography, which can have many MB."""
import contextlib
import ctypes
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.own_process import in_own_process

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2 as celaut
    from src.commands import chat as commands
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.manager import chat
    from src.utils import descriptor_block_index, descriptor_store
    from src.utils.config import ConfigManager
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MiB = 1024 * 1024
ENTRIES = 24
TEXT = 4 * MiB  # The text of one descriptor. Each entry has its own.
ALL = ENTRIES * TEXT


def _resident(field):
    with open("/proc/self/status") as status:
        return next(int(line.split()[1]) for line in status if line.startswith(field)) * 1024


def _growth(work):
    """``(result, bytes)``: how much the resident memory grows, at its peak, in ``work()``."""
    # Free memory of the setup goes back to the system: its reuse would not be seen.
    ctypes.CDLL(None).malloc_trim(0)
    Path("/proc/self/clear_refs").write_text("5")  # The peak starts at the memory of now.
    before = _resident("VmRSS")
    result = work()
    return result, _resident("VmHWM") - before


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ChatReaderMemoryTests(unittest.TestCase):

    def _conversation(self):
        """A conversation of ``ENTRIES`` messages whose signatures have ``TEXT`` each."""
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        real = ConfigManager.get
        for target, value in (
            ((ConfigManager, "get"), lambda config, key, default=None: storage.name
                if key == "STORAGE" else real(config, key, default)),
            ((descriptor_block_index, "add_file"), lambda path: None),
        ):
            patcher = patch.object(*target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        connection = sqlite3.connect(os.path.join(storage.name, "db"), check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        original = SQLConnection._connection
        SQLConnection._connection = connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.sql = SQLConnection()
        for n in range(ENTRIES):
            descriptor = celaut.Descriptor()
            descriptor.parts.add().text = bytes([65 + n]) * TEXT
            body = celaut.Signed.Body(bibliography=[descriptor], content=b"c")
            signed = celaut.Signed(body=body.SerializeToString(), signature=b"s")
            number = self.sql.open_chat_conversation(client_id="c") if n == 0 else 1
            self.sql.add_chat_message(
                client_id="c", conversation=number, from_operator=False, body=f"m{n}", ts=n,
                keep_per_client=ENTRIES, sealed=("h", "p", signed.SerializeToString().hex()))
            del descriptor, body, signed
        row = self.sql._execute("SELECT MAX(LENGTH(signature)) FROM chat_messages").fetchone()
        self.assertLess(row[0], 1000)  # The database has no text.

    def _to_file(self, command):
        with tempfile.TemporaryFile("w+") as out:
            with contextlib.redirect_stdout(out):
                ok, growth = _growth(command)
            self.assertTrue(ok)
            out.seek(0)
            return out.read(), growth

    @in_own_process
    def test_the_transcript_reads_no_descriptor(self):
        self._conversation()
        with patch.object(descriptor_store, "_get", side_effect=AssertionError("read")) as get:
            out, growth = self._to_file(lambda: commands.show_thread("c#1"))
        get.assert_not_called()
        self.assertEqual(len(out.splitlines()), ENTRIES)
        self.assertLess(growth, TEXT)

    @in_own_process
    def test_the_json_transcript_holds_one_signature(self):
        self._conversation()

        with patch("time.time", return_value=5):
            out, growth = self._to_file(lambda: commands.show_thread("c#1", as_json=True))

        # One signature, with its copies on the way out, is some 12 TEXT and does not grow
        # with ENTRIES. A list of all of them is 2 ALL.
        self.assertLess(growth, ALL)
        self.assertGreater(len(out), 2 * ALL)
        # The same bytes as the document in memory.
        document = {"ref": "c#1", "messages": list(chat.get_conversation_history("c#1")),
                    "read_at": 5}
        self.assertEqual(out, json.dumps(document, default=str) + "\n")

    def test_an_empty_stream_is_an_empty_array(self):
        for items in ([], [1], [1, 2]):
            for indent in (None, 2):
                self.assertEqual(json.dumps(items, indent=indent), "".join(
                    json.JSONEncoder(indent=indent).iterencode(
                        commands._OneAtATime(iter(items)))))

    @in_own_process
    def test_the_export_holds_one_signature(self):
        self._conversation()
        with patch.object(chat.node_identity, "get_node_public_key_hex", return_value="ab"), \
                patch.object(commands, "_sync_quietly"):
            out, growth = self._to_file(lambda: commands.export_thread("c#1"))
            self.assertLess(growth, ALL)  # As for the JSON transcript.
            # The same bytes as the document in memory.
            self.assertEqual(out, json.dumps(chat.export_conversation("c#1"), indent=2,
                                             sort_keys=True, ensure_ascii=False) + "\n")

    @in_own_process
    def test_the_thread_answer_holds_its_entries_one_time(self):
        self._conversation()

        thread, growth = _growth(lambda: chat.get_client_thread("c"))

        self.assertEqual(len(thread.entries), ENTRIES)
        self.assertGreater(thread.ByteSize(), ALL)
        # The answer is ALL. A list of the hexadecimal of each row is 2 ALL more.
        self.assertLess(growth, 2 * ALL)

    @in_own_process
    def test_the_check_of_a_document_keeps_no_signed_entry(self):
        items = []
        for n in range(ENTRIES):
            descriptor = celaut.Descriptor()
            descriptor.parts.add().text = bytes([65 + n]) * TEXT
            body = celaut.Signed.Body(bibliography=[descriptor])  # An empty ChatEntry.
            signed = celaut.Signed(body=body.SerializeToString(), signature=b"s")
            items.append({"sequence": 0, "conversation_id": 0, "ts": 0, "from_operator": False,
                          "body": "", "prev_hash": "", "signed": signed.SerializeToString().hex()})
            del descriptor, body, signed
        document = {"format": chat.EVIDENCE_FORMAT, "node": "n", "client_ref": "r",
                    "conversation_id": 0, "entries": items}

        with patch.object(chat.chat_signature, "verify_chain",
                          lambda entries, *_: (sum(1 for _ in entries) == ENTRIES, True, "")):
            result, growth = _growth(lambda: chat.verify_document(document))

        self.assertEqual((result["valid"], result["entries"]), (True, ENTRIES))
        self.assertLess(growth, ALL // 2)

    @in_own_process
    def test_the_references_are_read_without_the_texts(self):
        self._conversation()

        used, growth = _growth(self.sql.descriptor_references)

        self.assertEqual(len(used), ENTRIES)
        self.assertLess(growth, TEXT)


if __name__ == "__main__":
    unittest.main()
