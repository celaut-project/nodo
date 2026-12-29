"""A service goes in the registry one time (issue #825): ``partial_service.store_service``.

The services, the blocks and the ``.celaut.bee`` files are real, in a directory of their own
(the fixture of ``test_omit_filesystem.py``).
"""
import errno
import fcntl
import io
import os
import shutil
import threading
import unittest
from unittest.mock import Mock, patch

from tests import test_omit_filesystem as node

if node.IMPORT_ERROR is None:
    from bee_rpc import block_builder, client as bee
    from bee_rpc.client import Dir

    from protos import celaut_pb2 as celaut
    from protos import pack_pb2
    from protos.gateway_bee import StartService_input_indices
    from tests._block_receive import removal_can_run
    from src.commands import completion, remove, services, status, storage
    from src.commands.packer.zip_with_dockerfile import local_pack
    from src.gateway import utils as gateway_utils
    from src.gateway.iterables import abstract_input_service_iterable as aisi
    from src.manager import integrity
    from src.utils import partial_service
    from src.utils.hashing import hash_stream

LEFTOVER = ".tmp-0a"


def files_of(directory: str) -> dict:
    """The content of each file under ``directory``."""
    found = {}
    for path, _, names in os.walk(directory):
        for name in names:
            with open(os.path.join(path, name), "rb") as f:
                found[os.path.relpath(os.path.join(path, name), directory)] = f.read()
    return found


class StoreFixture(node.Fixture):
    def setUp(self):
        super().setUp()
        for module in (local_pack, gateway_utils, aisi):
            patcher = patch.multiple(module, REGISTRY=self.registry, METADATA_REGISTRY=self.metadata)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.service_id, self.block_ids = self.make_service("svc", b"S")
        self.arrived = os.path.join(self.root, "arrived")
        os.makedirs(self.arrived)
        self.entry = os.path.join(self.registry, self.service_id)
        self.files = files_of(self.entry)

    def incoming(self, name: str = "incoming") -> str:
        """The same service, in the directory where it arrives."""
        path = os.path.join(self.arrived, name)
        os.makedirs(path)
        for file, content in self.files.items():
            with open(os.path.join(path, file), "wb") as f:
                f.write(content)
        return path

    def pack(self, directory: str):
        with node.Quiet(), patch("src.packers.zip_with_dockerfile.pack_zip"), \
                patch("bee_rpc.client.parse_from_buffer", lambda **kwargs: iter([
                    pack_pb2.PackOutputServiceId(id=bytes.fromhex(self.service_id)),
                    Dir(dir=directory, _type=pack_pb2.Service)])):
            return local_pack._pack_and_register("a zip")

    def save(self, directory: str) -> bool:
        return gateway_utils.save_service(
            metadata=node.registry_pb2.Metadata(), service_dir=directory, service_hash=self.service_id)

    def assert_one_entry(self, files=None):
        self.assertEqual(os.listdir(self.registry), [self.service_id])
        self.assertEqual(files_of(self.entry), self.files if files is None else files)
        self.assertEqual(os.listdir(self.arrived), [])

    def assert_can_be_read(self):
        self.assertFalse(partial_service.is_partial(self.service_id))
        self.assertEqual(
            node.import_module._compute_service_hash(self.entry, self.spec), self.service_id)


class StoreTests(StoreFixture):
    def test_a_second_store_keeps_the_entry_and_removes_the_new_directory(self):
        for store in (self.pack, self.save):
            with self.subTest(store=store.__name__):
                self.assertTrue(store(self.incoming()))
                self.assert_one_entry()

    def test_a_pack_lets_no_removal_of_blocks_run_until_its_store(self):
        store, held = partial_service.store_service, []

        def watched(*args, **kwargs):
            held.append(not removal_can_run())
            return store(*args, **kwargs)

        directory = self.incoming()
        with patch.object(partial_service, "store_service", watched):
            self.assertTrue(self.pack(directory))
        self.assertEqual(held, [True])
        self.assertTrue(removal_can_run())

    def test_a_service_that_is_one_file(self):
        shutil.rmtree(self.entry)
        for _ in range(2):
            path = os.path.join(self.arrived, "file")
            with open(path, "wb") as f:
                f.write(celaut.Service().SerializeToString())
            self.assertTrue(self.save(path))
            self.assertTrue(os.path.isfile(self.entry))
            self.assertEqual(os.listdir(self.registry), [self.service_id])
            self.assertEqual(os.listdir(self.arrived), [])

    def test_two_stores_at_the_same_time_leave_one_entry(self):
        for stores in ((self.save, self.save), (self.save, self.pack)):
            with self.subTest(stores=[store.__name__ for store in stores]):
                shutil.rmtree(self.entry)
                # Both are after the check of the entry and before the move, if nothing stops it.
                both = threading.Barrier(2)
                keep_blocks = partial_service.keep_blocks

                def wait_for_the_other(*args, **kwargs):
                    try:
                        both.wait(1)
                    except threading.BrokenBarrierError:
                        pass
                    return keep_blocks(*args, **kwargs)

                results = []
                threads = [
                    threading.Thread(target=lambda s=store, d=self.incoming(str(i)): results.append(s(d)))
                    for i, store in enumerate(stores)
                ]
                with patch.object(partial_service, "keep_blocks", wait_for_the_other):
                    for thread in threads:
                        thread.start()
                    for thread in threads:
                        thread.join(30)
                self.assertEqual(len(results), 2)
                self.assertTrue(all(results))
                self.assert_one_entry()

    def test_a_complete_service_and_a_partial_one_at_the_same_time_leave_a_complete_one(self):
        shutil.rmtree(self.entry)
        partial, complete = self.incoming("partial"), self.incoming("complete")
        moved, asked, stored = threading.Event(), threading.Event(), []
        mark = partial_service.mark_partial

        def slow_mark(*args):
            moved.set()
            asked.wait(1)  # The complete service arrives before the marker is there.
            mark(*args)

        with patch.object(partial_service, "mark_partial", slow_mark):
            first = threading.Thread(target=lambda: stored.append(
                partial_service.store_service(self.service_id, partial, partial=True)))
            first.start()
            self.assertTrue(moved.wait(10))
            self.assertTrue(self.save(complete))
            asked.set()
            first.join(30)
        self.assertEqual(stored, [True])
        self.assert_one_entry()

    def test_a_move_that_fails_is_an_error(self):
        shutil.rmtree(self.entry)
        with patch("src.utils.partial_service.shutil.move", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertFalse(self.save(self.incoming("a")))
            with self.assertRaises(OSError):
                self.pack(self.incoming("b"))
        self.assertEqual(os.listdir(self.registry), [])

    def test_a_rename_that_fails_keeps_the_partial_entry(self):
        partial_service.mark_partial(self.service_id)
        rename = os.rename

        def fail(source, destination):
            if destination == self.entry and not os.path.basename(source).startswith(".tmp-old-"):
                raise OSError(errno.EIO, "damaged")
            rename(source, destination)

        with patch("os.rename", fail):
            self.assertFalse(self.save(self.incoming()))
        self.assertEqual(os.listdir(self.registry), [self.service_id])
        self.assertEqual(files_of(self.entry), {**self.files, ".nofs": b""})

    def test_a_service_from_another_file_system_has_its_id_only_when_it_is_complete(self):
        shutil.rmtree(self.entry)
        rename, copy, seen = os.rename, shutil.copy2, []

        def other_file_system(source, destination):
            if str(source).startswith(self.arrived) and str(destination).startswith(self.registry):
                raise OSError(errno.EXDEV, "another file system")
            rename(source, destination)

        def look(*args, **kwargs):
            seen.append(partial_service.service_names() + partial_service.all_service_ids())
            return copy(*args, **kwargs)

        # The default of ``copytree`` is the original function, so it is replaced there.
        copytree = shutil.copytree
        with patch("os.rename", other_file_system), \
                patch("shutil.copytree", lambda *a, **k: copytree(*a, **{**k, "copy_function": look})):
            self.assertTrue(self.save(self.incoming()))
        self.assertEqual(seen, [[]] * len(self.files))
        self.assert_one_entry()


class PartialEntryTests(StoreFixture):
    def test_a_complete_service_completes_a_partial_entry(self):
        for store in (self.save, self.pack):
            with self.subTest(store=store.__name__):
                partial_service.mark_partial(self.service_id)
                metadata = files_of(self.metadata)
                self.assertTrue(store(self.incoming()))
                self.assert_one_entry()
                self.assert_can_be_read()
                self.assertEqual(files_of(self.metadata), metadata)

    def test_a_complete_service_with_other_blocks_completes_a_partial_entry(self):
        """The same bytes can come with the filesystem inline."""
        with open(os.path.join(self.blocks, self.block_ids[0]), "rb") as f:
            filesystem = f.read()
        service = celaut.Service()
        service.container.init.entry_path.append("/bin/true")
        service.container.filesystem = filesystem
        partial_service.mark_partial(self.service_id)
        os.remove(os.path.join(self.blocks, self.block_ids[0]))
        path = os.path.join(self.arrived, "inline")
        with open(path, "wb") as f:
            f.write(service.SerializeToString())
        self.assertTrue(self.save(path))
        self.assertTrue(os.path.isfile(self.entry))
        with open(self.entry, "rb") as f:
            self.assertEqual(hash_stream([f.read()], self.spec).hex(), self.service_id)

    def test_a_partial_service_does_not_replace_a_complete_one(self):
        self.assertFalse(partial_service.store_service(self.service_id, self.incoming(), partial=True))
        self.assert_one_entry()

    def test_a_request_completes_a_partial_entry_only_with_the_content_of_the_id(self):
        class Request(aisi.AbstractInputServiceIterable):
            def generate(self):
                return iter(())

        other, _ = self.make_service("other", b"O")
        shutil.move(os.path.join(self.registry, other), os.path.join(self.root, "other"))
        partial_service.mark_partial(self.service_id)
        messages = [
            celaut.Hash(type=self.spec.id_bytes, value=bytes.fromhex(self.service_id)),
            Dir(dir=os.path.join(self.root, "other"), _type=celaut.Service),
        ]
        request = iter(list(bee.serialize_to_buffer(
            message_iterator=messages, indices=dict(StartService_input_indices))))
        with patch("src.gateway.client_gate.require_caller"), self.assertRaises(Exception):
            list(Request(request, Mock()))
        self.assertTrue(partial_service.is_partial(self.service_id))
        self.assertEqual(files_of(self.entry), {**self.files, ".nofs": b""})


def prune():
    with node.Quiet(), patch.object(storage, "_database_keys", set):
        assert storage.prune_blocks(remove=True)


class MissingBlockTests(StoreFixture):
    """The blocks of an incoming service are written before the store, without the lock."""

    def forget_the_entry(self):
        shutil.rmtree(self.entry)
        self.addCleanup(patch.stopall)

    def assert_nothing_stored(self):
        self.assertEqual(os.listdir(self.registry), [])

    def test_a_prune_before_a_save_or_a_pack_refuses_the_service(self):
        incoming = [self.incoming("save"), self.incoming("pack")]
        self.forget_the_entry()
        prune()
        with node.Quiet():
            self.assertFalse(self.save(incoming[0]))
        with self.assertRaises(partial_service.MissingBlocksError):
            self.pack(incoming[1])
        self.assert_nothing_stored()

    def test_a_prune_before_an_import_refuses_the_service(self):
        bee_file = self.export(self.service_id)
        self.forget(self.service_id, self.block_ids)
        store = partial_service.store_service

        def prune_first(*args, **kwargs):
            prune()
            return store(*args, **kwargs)

        with patch.object(partial_service, "store_service", prune_first):
            self.assertIsNone(self.do_import(bee_file))
        self.assert_nothing_stored()

    def test_the_partial_entry_of_before_stays(self):
        partial_service.mark_partial(self.service_id)
        os.remove(os.path.join(self.blocks, self.block_ids[0]))
        with node.Quiet():
            self.assertFalse(self.save(self.incoming()))
        self.assertEqual(os.listdir(self.registry), [self.service_id])
        self.assertEqual(files_of(self.entry), {**self.files, ".nofs": b""})

    def test_a_partial_service_does_not_need_the_blocks_of_its_filesystem(self):
        incoming = self.incoming()
        self.forget_the_entry()
        os.remove(os.path.join(self.blocks, self.block_ids[0]))
        self.assertTrue(partial_service.store_service(self.service_id, incoming, partial=True))
        self.assertTrue(partial_service.is_partial(self.service_id))

    def test_a_partial_service_needs_its_documents(self):
        service_id, _, _, document = node.ImportTests.make_service_with_document(self)
        incoming = os.path.join(self.arrived, "document")
        shutil.move(os.path.join(self.registry, service_id), incoming)
        os.remove(os.path.join(self.blocks, document))
        with self.assertRaises(partial_service.MissingBlocksError):
            partial_service.store_service(service_id, incoming, partial=True)
        self.assertEqual(os.listdir(self.registry), [self.service_id])


class RefusedImportTests(StoreFixture):
    def test_it_does_not_remove_the_blocks_of_a_service_that_a_store_moves(self):
        incoming, refused = self.incoming("incoming"), self.incoming("refused")
        shutil.rmtree(self.entry)
        staged, release = threading.Event(), threading.Event()
        move = shutil.move

        def slow_move(source, destination):
            result = move(source, destination)
            if source == incoming:  # The service is in the registry, not yet with its id.
                staged.set()
                release.wait(10)
            return result

        with patch("src.utils.partial_service.shutil.move", slow_move):
            store = threading.Thread(
                target=partial_service.store_service, args=(self.service_id, incoming))
            store.start()
            self.assertTrue(staged.wait(10))
            # The two have the same blocks, and they were not there before the import.
            discard = threading.Thread(
                target=node.import_module._discard, args=(None, refused, set()))
            discard.start()
            discard.join(1)
            release.set()
            store.join(30)
            discard.join(30)
        self.assert_one_entry()
        self.assertTrue(os.path.exists(os.path.join(self.blocks, self.block_ids[0])))


class StopFixture(StoreFixture):
    """The process stops during a store, as at a power failure: no cleanup of the store runs."""

    def stop(self, patched, store) -> None:
        """Run ``store`` in a child process that ``patched`` ends."""
        child = os.fork()
        if child == 0:
            try:
                with patched:
                    store()
            finally:
                os._exit(1)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), 7)

    def stop_between_the_renames(self, partial_id: str, incoming: str) -> None:
        """Stop the store of a complete service after it moved the partial entry away."""
        entry, rename = os.path.join(self.registry, partial_id), os.rename

        def end(source, destination):
            name = os.path.basename(source)
            if destination == entry and name.startswith(".tmp-") and not name.startswith(".tmp-old-"):
                os._exit(7)
            rename(source, destination)

        self.stop(patch("os.rename", end),
                  lambda: partial_service.store_service(partial_id, incoming))
        self.assertFalse(os.path.exists(entry))


class StopTests(StopFixture):
    def test_the_next_store_of_another_service_puts_the_partial_entry_back(self):
        partial_service.mark_partial(self.service_id)
        self.stop_between_the_renames(self.service_id, self.incoming())
        other, _ = self.make_service("other", b"O")
        path = os.path.join(self.arrived, "other")
        shutil.move(os.path.join(self.registry, other), path)

        self.assertTrue(partial_service.store_service(other, path))
        self.assertEqual(sorted(os.listdir(self.registry)), sorted([self.service_id, other]))
        self.assertEqual(files_of(self.entry), {**self.files, ".nofs": b""})

    def test_the_check_of_the_start_puts_the_partial_entry_back(self):
        partial_service.mark_partial(self.service_id)
        self.stop_between_the_renames(self.service_id, self.incoming())
        partial_service.check_blocks()
        self.assertEqual(os.listdir(self.registry), [self.service_id])
        self.assertEqual(files_of(self.entry), {**self.files, ".nofs": b""})

    def test_a_stop_after_the_store_does_not_bring_a_removed_service_back(self):
        partial_service.mark_partial(self.service_id)
        incoming, remove = self.incoming(), partial_service._remove

        def end(path):
            if os.path.exists(path):  # The removal of the entry of before.
                os._exit(7)
            remove(path)

        self.stop(patch.object(partial_service, "_remove", end),
                  lambda: partial_service.store_service(self.service_id, incoming))
        self.assert_can_be_read()
        shutil.rmtree(self.entry)
        partial_service.check_blocks()
        self.assertEqual(os.listdir(self.registry), [])


class PruneTests(StopFixture):
    """``storage:prune_blocks`` must not remove a block of a service that a store moves."""

    make_service_with_document = node.ImportTests.make_service_with_document

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.entry)
        self.service_id, _, filesystem, document = self.make_service_with_document()
        self.entry = os.path.join(self.registry, self.service_id)
        self.needed = [os.path.join(self.blocks, block) for block in (filesystem, document)]
        self.files = files_of(self.entry)

    def test_after_a_stop_between_the_renames(self):
        partial_service.mark_partial(self.service_id)
        self.stop_between_the_renames(self.service_id, self.incoming())
        prune()
        self.assertEqual(os.listdir(self.registry), [self.service_id])
        self.assertTrue(os.path.exists(self.needed[1]))  # The document of the partial service.

    def test_during_a_store(self):
        incoming = self.incoming()
        shutil.rmtree(self.entry)
        staged, release = threading.Event(), threading.Event()
        move = shutil.move

        def slow_move(source, destination):
            result = move(source, destination)
            if source == incoming:  # The service is in the registry, not yet with its id.
                staged.set()
                release.wait(10)
            return result

        with patch("src.utils.partial_service.shutil.move", slow_move):
            store = threading.Thread(
                target=partial_service.store_service, args=(self.service_id, incoming))
            store.start()
            self.assertTrue(staged.wait(10))
            pruning = threading.Thread(target=prune)
            pruning.start()
            pruning.join(1)
            release.set()
            store.join(30)
            pruning.join(30)
        self.assert_one_entry()
        self.assertEqual([os.path.exists(path) for path in self.needed], [True, True])


class OutputTests(StoreFixture):
    """An output that is blocked must not stop a store, so no message is written with the lock."""

    def locked(self) -> bool:
        fd = os.open(self.registry, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True
        finally:
            os.close(fd)

    def test_the_prune_writes_after_the_lock(self):
        self.make_service("unused", b"U")
        shutil.rmtree(self.entry)  # Its block has no entry, so the prune prints.
        test, locked = self, []

        class Output(io.StringIO):
            def write(self, text):
                locked.append(test.locked())
                return super().write(text)

        output = Output()
        with patch("sys.stdout", output), patch.object(storage, "_database_keys", set):
            storage.prune_blocks(remove=True)
        self.assertIn("deleted", output.getvalue())
        self.assertNotIn(True, locked)

    def test_the_check_of_the_start_logs_after_the_lock(self):
        os.remove(os.path.join(self.blocks, self.block_ids[0]))
        locked = []
        with patch.object(partial_service, "LOGGER", lambda text: locked.append(self.locked())):
            partial_service.check_blocks()
        self.assertEqual(locked, [False])


class RemoveTests(StopFixture):
    def remove(self):
        with node.Quiet(), patch.object(remove, "REGISTRY", self.registry), \
                patch.object(remove, "METADATA_REGISTRY", self.metadata), \
                patch.object(remove, "refuse_unwritable", return_value=False), \
                patch.object(remove, "_running_instances_of", return_value=[]), \
                patch("src.virtualizers.interface.remove_built_service", return_value=0):
            remove.remove(self.service_id)

    def test_a_service_removed_after_a_stop_does_not_come_back(self):
        partial_service.mark_partial(self.service_id)
        self.stop_between_the_renames(self.service_id, self.incoming())
        self.remove()
        partial_service.check_blocks()
        self.assertEqual(os.listdir(self.registry), [])

    def test_a_stop_during_the_recovery_does_not_bring_the_service_back(self):
        old = os.path.join(self.registry, f".tmp-old-{self.service_id}")
        shutil.copytree(self.entry, old)
        remove_path = partial_service._remove

        def end(path):
            if os.path.exists(path):
                os._exit(7)
            remove_path(path)

        self.stop(patch.object(partial_service, "_remove", end), partial_service.check_blocks)
        shutil.rmtree(self.entry)
        partial_service.check_blocks()
        self.assertEqual(os.listdir(self.registry), [])


class LeftoverTests(StoreFixture):
    """A store that stopped before its end leaves a name in the registry."""

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.registry, LEFTOVER))

    def test_it_is_not_a_service(self):
        self.assertEqual(partial_service.all_service_ids(), [self.service_id])
        self.assertEqual(partial_service.complete_service_ids(), [self.service_id])
        partial_service.blocks_in_use()  # It has no ``_.json``.
        self.assertEqual(completion.service_candidates(self.registry, None), [self.service_id])
        self.assertEqual(status._counts(os.path.join(self.root, "no.sqlite"), self.registry)["services"], 1)

        with patch.object(services, "REGISTRY", self.registry), \
                patch("src.commands._catalogue.emit_json") as emitted:
            services.services_command(["--json"])
        self.assertEqual([s["id"] for s in emitted.call_args[0][0]["services"]], [self.service_id])

        get = integrity.ConfigManager().get
        paths = {"REGISTRY": self.registry, "METADATA_REGISTRY": self.metadata}
        with patch.object(integrity.ConfigManager, "get",
                          side_effect=lambda key, default=None: paths.get(key) or get(key, default)):
            report = integrity.check_integrity(fix=True)
        self.assertEqual((report["issues"], report["checked"]), ([], 1))

    def test_a_refused_import_still_removes_its_blocks(self):
        bee_file = self.export(self.service_id)
        self.forget(self.service_id, self.block_ids)
        self.assertIsNone(self.do_import(bee_file, integrity_hash="00" * 32))
        self.assertEqual(os.listdir(self.blocks), [])

    def test_the_next_store_removes_it(self):
        self.save(self.incoming())
        self.assert_one_entry()


if __name__ == "__main__":
    unittest.main()
