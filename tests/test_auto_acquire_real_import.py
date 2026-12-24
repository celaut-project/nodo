"""The automatic path with the real `import_bee` of a real `.celaut.bee` (audit N2, N3, F3).

The other tests of the automatic path patch `import_bee`, so they cannot see what the import
writes to the registry, to the metadata and to the block directory. These build services
with bee-rpc in a directory of their own, export them, serve them from 127.0.0.1, and run
`source_application._download_checked` on them.
"""
import http.server
import io
import multiprocessing
import os
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from functools import partial
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from bee_rpc import block_builder
    from bee_rpc.utils import Enviroment, block_pointer, modify_env

    from tests.config_bootstrap import load_example_config
    load_example_config()

    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.commands import export_bee as export_module
    from src.commands import import_bee as import_module
    from src.core_services import source_application as sa
    from src.core_services import source_download as sd
    from src.utils import block_receive, partial_service
    from tests._block_receive import removal_can_run
    from src.utils.hashing import get_configured_hash_spec
    import src.packers.zip_with_dockerfile as packer
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

WANTED = "ab" * 32
MIB = 1 << 20
# Over the size that bee-rpc puts inline, so that the service has a block in the block directory.
BLOCK_BYTES = 300_000


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RealImportTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="nodo-auto-acquire-real-")
        self.addCleanup(shutil.rmtree, self.root, True)
        join = partial(os.path.join, self.root)
        self.blocks, self.cache = join("blocks") + os.sep, join("cache") + os.sep
        self.registry, self.metadata = join("registry") + os.sep, join("metadata") + os.sep
        self.served = join("served")
        for directory in (self.blocks, self.cache, self.registry, self.metadata, self.served):
            os.makedirs(directory)
        modify_env(cache_dir=self.cache, block_dir=self.blocks)
        self.addCleanup(modify_env, cache_dir=packer.CACHE, block_dir=packer.BLOCKDIR)

        real_get = sa._env_manager.get  # the ConfigManager is one object for all modules
        for patcher in (
            patch.object(import_module, "REGISTRY", self.registry),
            patch.object(import_module, "METADATA_REGISTRY", self.metadata),
            patch.object(import_module, "VALIDATE_ON_IMPORT", True),
            patch.object(export_module, "REGISTRY", self.registry),
            patch.object(export_module, "METADATA", self.metadata),
            patch("src.commands.__by_tag.METADATA", self.metadata),
            patch.object(sa._env_manager, "get", side_effect=lambda key, default=None: (
                self.cache if key == "CACHE" else real_get(key, default)
            )),
            patch.object(sd, "address_is_allowed", lambda address: address == "127.0.0.1"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        if hasattr(import_module, "BLOCKDIR"):
            patcher = patch.object(import_module, "BLOCKDIR", self.blocks)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.spec = get_configured_hash_spec()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=self.served))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_address[1]}/"

    # --- helpers

    def _make_service(self, tag: str, seed: bytes, entry: str = "/bin/true"):
        """A service in the registry with one block of its own; its id and its block id."""
        big = os.path.join(self.root, "big.bin")
        with open(big, "wb") as f:
            f.write(seed * BLOCK_BYTES)
        block, _ = block_builder.create_block(file_path=big, copy=True)
        os.remove(big)
        service = celaut.Service()
        service.container.filesystem = block_pointer(block_id=block).SerializeToString()
        service.container.init.entry_path.append(entry)
        _, built = block_builder.build_multiblock(pf_object_with_block_pointers=service, blocks=[block])
        service_id = import_module._compute_service_hash(built, self.spec)
        shutil.move(built, os.path.join(self.registry, service_id))
        self._write_metadata(service_id, tag)
        return service_id, block.hex()

    def _write_metadata(self, service_id: str, tag: str):
        metadata = registry_pb2.Metadata(hashtag=registry_pb2.Metadata.HashTag(
            hash=[celaut.Hash(type=self.spec.id_bytes, value=bytes.fromhex(service_id))],
            tag=[tag],
        ))
        with open(os.path.join(self.metadata, service_id), "wb") as f:
            f.write(metadata.SerializeToString())

    def _tags(self, service_id: str):
        metadata = registry_pb2.Metadata()
        with open(os.path.join(self.metadata, service_id), "rb") as f:
            metadata.ParseFromString(f.read())
        return list(metadata.hashtag.tag)

    def _export(self, service_id: str, name: str) -> str:
        with redirect_stdout(io.StringIO()):
            export_module.export_bee(service_id, self.served)
        produced = [f for f in os.listdir(self.served) if f.startswith(service_id[:6])]
        os.rename(os.path.join(self.served, produced[0]), os.path.join(self.served, name))
        return self.base + name

    def _forget(self, service_id: str, block_id: str = None):
        """The node does not hold ``service_id`` (nor its block) any more."""
        shutil.rmtree(os.path.join(self.registry, service_id))
        os.remove(os.path.join(self.metadata, service_id))
        if block_id:
            path = os.path.join(self.blocks, block_id)
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)

    def _download_checked(self, url: str, service_id: str) -> bool:
        with redirect_stdout(io.StringIO()):
            return sa._download_checked(url, service_id, 50 * MIB)

    # --- the service that was asked for

    def test_the_service_that_was_asked_for_is_imported(self):
        wanted, block = self._make_service("wanted", b"W")
        url = self._export(wanted, "wanted.celaut.bee")
        self._forget(wanted, block)

        self.assertTrue(self._download_checked(url, wanted))

        self.assertEqual(os.listdir(self.registry), [wanted])
        self.assertEqual(self._tags(wanted), ["wanted"])
        self.assertIn(block, os.listdir(self.blocks))
        self.assertEqual(os.listdir(os.path.join(self.cache, "source_downloads")), [])

    # --- audit F3

    def _cache_files(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.cache) for d, _, fs in os.walk(self.cache) for f in fs)

    def test_the_blocks_of_a_service_that_is_refused_are_removed(self):
        other, block = self._make_service("other", b"O")
        url = self._export(other, "other.celaut.bee")
        self._forget(other, block)
        blocks_before, cache_before = sorted(os.listdir(self.blocks)), self._cache_files()

        self.assertFalse(self._download_checked(url, WANTED))

        self.assertEqual(sorted(os.listdir(self.blocks)), blocks_before)
        self.assertNotIn(block, os.listdir(self.blocks))
        self.assertEqual(self._cache_files(), cache_before)
        self.assertEqual(os.listdir(self.registry), [])

    def test_a_block_that_a_service_of_the_registry_needs_stays(self):
        held, block = self._make_service("held", b"S", entry="/bin/true")
        other, same_block = self._make_service("other", b"S", entry="/bin/false")
        self.assertEqual(block, same_block)
        url = self._export(other, "other.celaut.bee")
        self._forget(other)  # its block is the block of `held`

        self.assertFalse(self._download_checked(url, WANTED))

        self.assertIn(block, os.listdir(self.blocks))
        self.assertEqual(os.listdir(self.registry), [held])

    def test_a_block_that_was_there_before_stays(self):
        other, block = self._make_service("other", b"O")
        url = self._export(other, "other.celaut.bee")
        self._forget(other)  # an orphan block, but not one that this import added

        self.assertFalse(self._download_checked(url, WANTED))

        self.assertIn(block, os.listdir(self.blocks))

    # --- nodo#858: imports at the same time

    def _import(self, path: str, service_id: str):
        return import_module.import_bee(path, integrity_hash=service_id)

    def _overlap(self, first, second):
        """``first`` and ``second`` are calls of ``_import``. ``second`` receives its blocks
        while ``first`` is after its own receive and before its check, and it stays there
        until ``first`` ends. The results of both."""
        received, first_ended, results = threading.Event(), threading.Event(), {}
        compute, main = import_module._compute_service_hash, threading.current_thread()
        other = threading.Thread(target=lambda: results.update(second=self._import(*second)))

        def hooked(*args, **kwargs):
            if threading.current_thread() is main:
                other.start()
                self.assertTrue(received.wait(30))
            else:
                received.set()
                self.assertTrue(first_ended.wait(30))
            return compute(*args, **kwargs)

        with patch.object(import_module, "_compute_service_hash", hooked), \
                redirect_stdout(io.StringIO()):
            try:
                results["first"] = self._import(*first)
                self.blocks_after_first = set(os.listdir(self.blocks))
            finally:
                first_ended.set()
                other.join(30)
        return results["first"], results["second"]

    def _file(self, url: str) -> str:
        return os.path.join(self.served, url.rsplit("/", 1)[1])

    def test_a_refused_import_keeps_the_block_that_an_import_in_progress_needs(self):
        refused, block = self._make_service("refused", b"S", entry="/bin/true")
        wanted, same_block = self._make_service("wanted", b"S", entry="/bin/false")
        self.assertEqual(block, same_block)
        refused_file = self._file(self._export(refused, "refused.celaut.bee"))
        wanted_file = self._file(self._export(wanted, "wanted.celaut.bee"))
        self._forget(refused)
        self._forget(wanted, block)

        first, second = self._overlap((refused_file, WANTED), (wanted_file, wanted))

        self.assertIsNone(first)
        self.assertEqual(second, wanted)
        self.assertIn(block, os.listdir(self.blocks))
        self.assertEqual(os.listdir(self.registry), [wanted])

    def test_two_refused_imports_at_the_same_time_leave_no_block(self):
        one, block_one = self._make_service("one", b"1")
        two, block_two = self._make_service("two", b"2")
        one_file = self._file(self._export(one, "one.celaut.bee"))
        two_file = self._file(self._export(two, "two.celaut.bee"))
        self._forget(one, block_one)
        self._forget(two, block_two)
        before = set(os.listdir(self.blocks))

        self.assertEqual(self._overlap((one_file, WANTED), (two_file, WANTED)), (None, None))

        self.assertIn(block_one, self.blocks_after_first)  # The second import was in progress.
        self.assertEqual(set(os.listdir(self.blocks)), before)

    def test_a_call_of_another_process_that_receives_blocks_delays_the_removal(self):
        other, block = self._make_service("other", b"O")
        path = self._file(self._export(other, "other.celaut.bee"))
        self._forget(other, block)
        context = multiprocessing.get_context("fork")
        holds, end = context.Event(), context.Event()

        def receive():
            with block_receive.Receive(self.registry, self.blocks):
                holds.set()
                end.wait(30)

        process = context.Process(target=receive)
        process.start()
        self.addCleanup(process.kill)
        self.assertTrue(holds.wait(30))

        with redirect_stdout(io.StringIO()):
            self.assertIsNone(self._import(path, WANTED))
        self.assertIn(block, os.listdir(self.blocks))

        end.set()
        process.join(30)
        self.assertEqual(process.exitcode, 0)
        self.assertNotIn(block, os.listdir(self.blocks))

    def test_a_removal_waits_for_a_registry_that_can_be_read(self):
        held, _ = self._make_service("held", b"H")
        other, block = self._make_service("other", b"O")
        path = self._file(self._export(other, "other.celaut.bee"))
        self._forget(other, block)
        manifest = os.path.join(self.registry, held, "_.json")
        os.rename(manifest, manifest + ".away")

        with redirect_stdout(io.StringIO()):
            self.assertIsNone(self._import(path, WANTED))
        self.assertIn(block, os.listdir(self.blocks))

        os.rename(manifest + ".away", manifest)
        block_receive.Receive(self.registry, self.blocks).release()

        self.assertNotIn(block, os.listdir(self.blocks))
        self.assertEqual(os.listdir(self.blocks.rstrip(os.sep) + ".receiving"), [])

    def test_a_removal_does_not_wait_for_the_lock_of_the_registry(self):
        block = "ab" * 32
        path = os.path.join(self.blocks, block)
        open(path, "wb").close()
        block_receive.Receive(self.registry, self.blocks).release()  # It makes the folder.
        removal = threading.Thread(
            target=block_receive.remove_pending, args=(self.registry, self.blocks))
        with partial_service.registry_lock(self.registry):
            block_receive.remove_later([block], self.blocks)
            removal.start()
            removal.join(10)
            self.assertFalse(removal.is_alive())
            self.assertTrue(os.path.exists(path))
            # It left the exclusive lock: a new call does not wait.
            block_receive.Receive(self.registry, self.blocks).release()

        block_receive.remove_pending(self.registry, self.blocks)

        self.assertFalse(os.path.exists(path))

    def test_the_first_call_holds_the_lock_with_no_block_folder_yet(self):
        shutil.rmtree(self.blocks)
        with block_receive.Receive(self.registry, self.blocks):
            with patch.object(Enviroment, "block_dir", self.blocks):
                self.assertFalse(removal_can_run())

    def test_a_record_that_is_not_a_list_of_ids_does_not_stop_the_removal(self):
        block = "ab" * 32
        path = os.path.join(self.blocks, block)
        open(path, "wb").close()
        folder = self.blocks.rstrip(os.sep) + ".receiving"
        with block_receive.Receive(self.registry, self.blocks):
            block_receive.remove_later([block], self.blocks)
            for name, content in (("a", "5"), ("b", "[1]"), ("c", "{"), ("d", '{"x": 1}')):
                with open(os.path.join(folder, name + ".json"), "w") as f:
                    f.write(content)

        self.assertFalse(os.path.exists(path))
        self.assertEqual(os.listdir(folder), [])

    @unittest.skipIf(os.geteuid() == 0, "root writes in each folder")
    def test_with_a_lock_folder_that_cannot_be_made_imports_work_and_remove_nothing(self):
        wanted, _ = self._make_service("wanted", b"W")
        other, block = self._make_service("other", b"O")
        wanted_file = self._file(self._export(wanted, "wanted.celaut.bee"))
        other_file = self._file(self._export(other, "other.celaut.bee"))
        self._forget(wanted)
        self._forget(other, block)
        os.chmod(self.root, 0o500)  # The parent of the block folder.
        self.addCleanup(os.chmod, self.root, 0o700)

        with redirect_stdout(io.StringIO()):
            self.assertEqual(self._import(wanted_file, wanted), wanted)
            self.assertIsNone(self._import(other_file, WANTED))

        self.assertIn(block, os.listdir(self.blocks))
        self.assertFalse(os.path.exists(self.blocks.rstrip(os.sep) + ".receiving"))

    # --- audit N3

    def test_a_source_that_serves_a_service_that_the_node_holds_does_not_change_its_tags(self):
        held, _ = self._make_service("other", b"O")
        self._write_metadata(held, "evil")
        url = self._export(held, "evil.celaut.bee")
        self._write_metadata(held, "other")  # what the node has

        self.assertFalse(self._download_checked(url, WANTED))

        self.assertEqual(self._tags(held), ["other"])
        self.assertEqual(os.listdir(self.registry), [held])
        self.assertEqual(os.listdir(self.metadata), [held])

    def test_the_wanted_service_that_arrived_meanwhile_keeps_its_tags(self):
        wanted, _ = self._make_service("evil", b"W")
        url = self._export(wanted, "wanted.celaut.bee")
        self._write_metadata(wanted, "mine")  # a peer gave it with these tags in the meantime
        with redirect_stdout(io.StringIO()):
            self.assertEqual(
                import_module.import_bee(
                    os.path.join(self.served, "wanted.celaut.bee"), integrity_hash=wanted, keep_metadata=True
                ),
                wanted,
            )
            self.assertTrue(self._download_checked(url, wanted))
        self.assertEqual(self._tags(wanted), ["mine"])

    def test_metadata_that_names_a_held_service_does_not_keep_the_content_out_of_the_registry(self):
        # The file says it is `held` (that the node has), and its content is `wanted`. Whether
        # the registry holds the service was read from the id that the metadata says, so the
        # content was thrown away and the import still said `wanted`.
        held, _ = self._make_service("held", b"H")
        wanted, block = self._make_service("wanted", b"W")
        with open(os.path.join(self.metadata, wanted), "wb") as f:
            f.write(registry_pb2.Metadata(hashtag=registry_pb2.Metadata.HashTag(
                hash=[celaut.Hash(type=self.spec.id_bytes, value=bytes.fromhex(held))],
            )).SerializeToString())
        url = self._export(wanted, "lies.celaut.bee")
        self._forget(wanted, block)

        self.assertTrue(self._download_checked(url, wanted))

        self.assertTrue(os.path.isdir(os.path.join(self.registry, wanted)))
        self.assertEqual(self._tags(held), ["held"])

    # --- audit N2

    def test_a_service_that_another_thread_saves_during_the_import_is_kept(self):
        other, block = self._make_service("other", b"O")
        url = self._export(other, "other.celaut.bee")
        self._forget(other, block)
        concurrent = "cd" * 32
        real_import = import_module.import_bee

        def import_while_a_gateway_thread_saves(path, *args, **kwargs):
            # For example a StartService that carried its service, saved in the meantime.
            os.makedirs(os.path.join(self.registry, concurrent))
            open(os.path.join(self.metadata, concurrent), "wb").close()
            return real_import(path, *args, **kwargs)

        with patch.object(import_module, "import_bee", side_effect=import_while_a_gateway_thread_saves):
            self.assertFalse(self._download_checked(url, WANTED))

        self.assertEqual(os.listdir(self.registry), [concurrent])
        self.assertEqual(os.listdir(self.metadata), [concurrent])


if __name__ == "__main__":
    unittest.main()
