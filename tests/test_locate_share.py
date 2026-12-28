"""LocateShare sends the network share, not an id of it (#783).

The request holds the domain with its descriptors, the name, the variable and its value.
The node that is asked compares it by structure with the shares that it holds.
"""
from tests import network_fixtures
from tests.config_bootstrap import load_example_config

load_example_config()

import os
import shutil
import tempfile
import time
import unittest
from concurrent import futures
from unittest.mock import patch

import grpc
from bee_rpc.utils import Enviroment, modify_env

from protos import celaut_pb2 as celaut, celaut_pb2_grpc
from protos.gateway_bee import rpc_input, rpc_output
from src.gateway import gateway as gateway_module
from src.manager import share_location as sl
from src.utils import descriptor_block_index, descriptor_blocks, descriptor_file
from src.utils import shared_filesystems as sf
from src.utils.bee_client import BeeClient
from src.virtualizers.microvm import paths, shares, virtiofs as vf
from tests.bibliography_helper import descriptor_of, with_bibliography, with_filesystem
from tests.share_policies import add_share

DOMAIN_FORMAL = network_fixtures.network("hdfs").domain.descriptor.parts


def _service(env="DATASET", value=b"cluster=${HDFS_CLUSTER}", descriptor=None, extra_network=None):
    """A service with a network share, in catalog form. ``extra_network`` goes first, so
    that the bibliography of the service has other entries and other indexes."""
    filesystem = celaut.Service.Container.Filesystem()
    branch = celaut.Service.Container.Filesystem.ItemBranch(name="data")
    branch.filesystem.SetInParent()
    add_share(branch, {"share_network": b"1" if extra_network else b"0",
                       "share_tag": b"x", "share_env": env.encode()})
    filesystem.branch.append(branch)
    service = celaut.Service()
    if extra_network:
        service.network.append(extra_network)
    network = network_fixtures.network("hdfs", formal=value)
    if descriptor is not None:
        network.domain.descriptor.CopyFrom(descriptor)
    service.network.append(network)
    return with_filesystem(service, filesystem)


def _ref(service, **env):
    [ref] = sf.network_refs(service, {k: v.encode() for k, v in env.items()})
    return ref


def _share(**changes):
    fields = dict(domain=celaut.Policy(descriptor=descriptor_of(b"a kind of network"),
                                       value=b"name=hdfs"),
                  bibliography=None, name="x", env="DATASET", env_value=b"photos")
    fields.update(changes)
    return sf.NetworkShare(**fields)


def _domain(formal, value=b"name=hdfs"):
    return celaut.Policy(descriptor=descriptor_of(formal), value=value)


class SameShareTests(unittest.TestCase):
    def test_two_bibliographies_give_one_share(self):
        # A network before it and a second one in the bibliography: other indexes.
        other = network_fixtures.network("example.com")
        first = with_bibliography(_service())
        second = with_bibliography(_service(extra_network=other))
        a = _ref(first, HDFS_CLUSTER="prod", DATASET="photos")
        b = _ref(second, HDFS_CLUSTER="prod", DATASET="photos")
        catalog = _ref(_service(), HDFS_CLUSTER="prod", DATASET="photos")
        self.assertNotEqual(list(first.bibliography), list(second.bibliography))
        for ref in (b, catalog):
            self.assertTrue(sf.same_share(a.network_share, ref.network_share))
            self.assertEqual(a.share_id, ref.share_id)

    def test_each_field_of_the_share_counts(self):
        for change in (dict(domain=_domain(b"another kind")),
                       dict(domain=_domain(b"a kind of network", value=b"name=other")),
                       dict(name="y"), dict(env="OTHER"), dict(env_value=b"movies")):
            with self.subTest(change=change):
                self.assertFalse(sf.same_share(_share(), _share(**change)))
                self.assertNotEqual(_share().local_key(), _share(**change).local_key())

    def test_the_formal_decides(self):
        ours = _domain(b"a kind of network")
        self.assertTrue(sf.same_share(_share(domain=ours), _share(
            domain=_domain(b"a kind of network"))))
        self.assertFalse(sf.same_share(_share(domain=ours), _share(
            domain=_domain(b"another kind"))))

    def test_a_domain_with_no_part_is_no_share(self):
        empty = _share(domain=_domain(b""))
        self.assertFalse(sf.same_share(empty, empty))
        with self.assertRaisesRegex(ValueError, "no domain with a formal"):
            sf.NetworkShare.from_request(empty.to_request())
        with self.assertRaisesRegex(ValueError, "no domain with a formal"):
            sf.NetworkShare.from_request(celaut.ShareLocationRequest(name="x"))

    def test_a_value_with_a_variable_is_refused(self):
        for value in (b"cluster=${HDFS_CLUSTER}", b"cluster=a${HDFS_CLUSTER}"):
            request = _share(domain=_domain(b"a kind of network", value=value)).to_request()
            with self.assertRaisesRegex(ValueError, "still has a"):
                sf.NetworkShare.from_request(request)

    def test_the_request_has_only_the_entries_that_the_domain_names(self):
        service = with_bibliography(_service(extra_network=network_fixtures.network("example.com")))
        share = _ref(service, HDFS_CLUSTER="prod").network_share
        request = share.to_request()
        alone = descriptor_file.message_bibliography([celaut.Policy(
            descriptor=network_fixtures.network("hdfs").domain.descriptor)])
        self.assertEqual(list(request.bibliography), list(alone))
        self.assertLess(len(request.bibliography), len(service.bibliography))
        self.assertTrue(sf.same_share(share, sf.NetworkShare.from_request(request)))
        # The share of the service does not change.
        self.assertEqual(share.bibliography, service.bibliography)


class _ShareTree(unittest.TestCase):
    """Block folders and a tree of shares of this test."""

    def setUp(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        saved = (Enviroment.cache_dir, Enviroment.block_dir, Enviroment.block_depth)
        # The cleanups run last to first: the folders go back before they are removed.
        self.addCleanup(lambda: (setattr(Enviroment, "cache_dir", saved[0]),
                                 setattr(Enviroment, "block_dir", saved[1]),
                                 setattr(Enviroment, "block_depth", saved[2])))
        for name in ("cache", "blocks", "node", "sockets"):
            os.makedirs(os.path.join(root, name))
        modify_env(cache_dir=os.path.join(root, "cache") + "/",
                   block_dir=os.path.join(root, "blocks") + "/", block_depth=10)
        descriptor_blocks._text_ids.clear()
        descriptor_blocks._body_ids.clear()
        patcher = patch.object(paths, "cache_root", return_value=os.path.join(root, "node"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sockets = os.path.join(root, "sockets")
        self.base = str(vf.shared_fs_base_dir(paths.cache_root()))

    def join(self, ref, vm="vm-a", record=True, exported=False, network=True):
        mount = vf.mount_for(ref, self.base, exported=exported, network=network)
        return vf.attach_virtiofs_backends(
            [mount], vm, base_dir=self.base, socket_dir=self.sockets,
            virtiofsd_binary="virtiofsd", spawn_fn=lambda command, log: 1,
            pid_alive_fn=lambda pid: False,
            records={ref.share_id: lambda: ref.network_share.as_stored()
                     .to_request().SerializeToString()}
            if record and ref.network_share else None,
        )[1]

    def leave(self, state, vm="vm-a"):
        vf.teardown_virtiofs_for_vm(vm, state, base_dir=self.base, kill_fn=lambda pid: None)


class DescriptionTests(_ShareTree):
    def test_the_disk_does_not_hold_the_value_of_a_secret_name(self):
        ref = _ref(_service(env="DB_PASSWORD"), HDFS_CLUSTER="prod", DB_PASSWORD="hunter2")
        self.join(ref)
        share = ref.network_share
        record = vf.load_share_domain(self.base, ref.share_id)
        self.assertNotIn(b"hunter2", record)
        # The name of the directory is not a digest that a reader can compute from a guess.
        self.assertNotEqual(ref.share_id, sf.network_share_id(
            descriptor_file.local_hash(share.domain.descriptor, share.bibliography).encode(),
            share.domain.value, share.name, share.env, b"hunter2"))
        # A peer sends the value, and the node finds the share.
        asked = sf.NetworkShare.from_request(share.to_request())
        self.assertTrue(shares.holds_same_network_share(asked))
        # Another value, or the recorded digest as the value, is another share.
        recorded = celaut.ShareLocationRequest.FromString(record).env_value
        for value in (b"other", recorded):
            with self.subTest(value=value):
                other = _ref(_service(env="DB_PASSWORD"), HDFS_CLUSTER="prod", DB_PASSWORD=value.decode())
                self.assertFalse(shares.holds_same_network_share(other.network_share))

    def test_the_first_member_writes_it_and_the_last_one_removes_it(self):
        ref = _ref(_service(), HDFS_CLUSTER="prod")
        first = self.join(ref)
        record = vf.load_share_domain(self.base, ref.share_id)
        self.assertTrue(sf.same_share(ref.network_share, sf.NetworkShare.from_request(
            celaut.ShareLocationRequest.FromString(record))))
        second = self.join(ref, vm="vm-b")
        self.leave(first)
        self.assertEqual(vf.load_share_domain(self.base, ref.share_id), record)
        self.leave(second, vm="vm-b")
        self.assertIsNone(vf.load_share_domain(self.base, ref.share_id))
        self.assertFalse(shares.holds_same_network_share(ref.network_share))

    def test_a_share_with_no_description_is_found_in_the_same_directory(self):
        ref = _ref(_service(), HDFS_CLUSTER="prod")
        self.join(ref, record=False)
        self.assertIsNone(vf.load_share_domain(self.base, ref.share_id))
        self.assertTrue(shares.holds_same_network_share(ref.network_share))
        directory = vf.shared_dir(self.base, ref.share_id)
        (directory / "kept").write_text("data")
        # The key holds the local hash of the domain.
        self.assertEqual(ref.share_id, sf.network_share_id(
            descriptor_file.local_hash(ref.network_share.domain.descriptor,
                                       ref.network_share.bibliography).encode(),
            b"cluster=prod\nname=hdfs", "x", "DATASET", b""))
        # The next member writes the description and uses the same directory.
        self.join(ref, vm="vm-b")
        self.assertIsNotNone(vf.load_share_domain(self.base, ref.share_id))
        self.assertEqual((directory / "kept").read_text(), "data")

    def test_a_text_that_spells_a_reference_has_another_key(self):
        held = _ref(_service(), HDFS_CLUSTER="prod")
        self.join(held)
        share = held.network_share
        text = descriptor_file.formal_text(share.domain.descriptor)
        spelled = celaut.Descriptor()
        spelled.parts.add(text=text)
        other = sf.NetworkShare(domain=celaut.Policy(descriptor=spelled, value=share.domain.value),
                                bibliography=[], name=share.name, env=share.env)
        self.assertNotEqual(other.local_key(), held.share_id)
        self.assertTrue(any(p.WhichOneof("part") == "ref" for p in share.domain.descriptor.parts))
        self.assertFalse(shares.holds_same_network_share(other))
        self.assertTrue(shares.holds_same_network_share(share))


class RpcTests(_ShareTree):
    """LocateShare on a real gRPC server."""

    def setUp(self):
        super().setUp()
        patcher = patch.object(gateway_module, "require_caller",
                               side_effect=lambda context, client_id: client_id or "anonymous")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        celaut_pb2_grpc.add_GatewayServicer_to_server(gateway_module.Gateway(), self.server)
        port = self.server.add_insecure_port("127.0.0.1:0")
        self.server.start()
        channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.addCleanup(lambda: (channel.close(), self.server.stop(None)))
        self.counts = {"sent": 0, "pace": 0.0}
        counts = self.counts

        class Count(grpc.StreamStreamClientInterceptor):
            def intercept_stream_stream(self, continuation, details, request_iterator):
                def counted():
                    for message in request_iterator:
                        counts["sent"] += message.ByteSize()
                        yield message
                        # A slow link: the skip requests of the node arrive before the
                        # sender reaches the next block.
                        time.sleep(counts["pace"])
                return continuation(details, counted())

        self.channel = grpc.intercept_channel(channel, Count())

    def ask(self, share):
        answer = BeeClient.locate_share(self.channel, share, client_id="c" * 32, timeout=60)
        # ``held`` false is an empty message, and bee-rpc gives no message for it.
        return bool(answer and answer.held)

    def test_held_and_not_held(self):
        ref = _ref(_service(), HDFS_CLUSTER="prod", DATASET="photos")
        self.assertFalse(self.ask(ref.network_share))
        state = self.join(ref)
        self.assertTrue(self.ask(ref.network_share))
        # The same share from a service with a bibliography with other indexes.
        other = with_bibliography(_service(extra_network=network_fixtures.network("example.com")))
        self.assertTrue(self.ask(
            _ref(other, HDFS_CLUSTER="prod", DATASET="photos").network_share))
        self.assertFalse(self.ask(
            _ref(_service(), HDFS_CLUSTER="test", DATASET="photos").network_share))
        self.leave(state)
        self.assertFalse(self.ask(ref.network_share))

    def test_a_variable_that_is_replaced_finds_a_member_with_the_same_value(self):
        # The member got the value in its environment. The other service writes it.
        self.join(_ref(_service(), HDFS_CLUSTER="prod"))
        self.assertTrue(self.ask(_ref(_service(value=b"cluster=prod")).network_share))

    def test_a_domain_that_the_node_does_not_know_is_not_held(self):
        self.assertFalse(self.ask(_share()))

    def test_a_parent_share_is_never_reported(self):
        ref = _ref(_service(), HDFS_CLUSTER="prod")
        self.join(ref, exported=True, network=False)
        self.assertFalse(self.ask(ref.network_share))

    def _joined_with_documents(self):
        """A held share of a service with a bibliography, and the bytes of its request."""
        ref = _ref(with_bibliography(_service()), HDFS_CLUSTER="prod")
        self.join(ref)
        # The node does this when it starts.
        self.addCleanup(setattr, Enviroment, "resolve_block", Enviroment.resolve_block)
        descriptor_block_index.use()
        descriptor_block_index.build()
        whole = ref.network_share.to_request().ByteSize()
        self.assertGreater(whole, 200_000)
        return ref, whole

    def test_the_documents_of_the_domain_do_not_cross_to_a_peer_that_holds_them(self):
        # The client and the node are one process with one folder of blocks, so the node
        # holds the documents from the start.
        ref, whole = self._joined_with_documents()
        self.counts["pace"] = 0.05
        for _ in range(2):
            self.counts["sent"] = 0
            self.assertTrue(self.ask(ref.network_share))
            self.assertLess(self.counts["sent"], whole / 4,
                            f"{self.counts['sent']} bytes crossed for a request of {whole} bytes")

    def test_the_node_reads_the_documents_that_cross_as_blocks(self):
        # A caller with no block_skip sends each block in full. The node reads them in message
        # mode: the share that it compares has the documents.
        ref, whole = self._joined_with_documents()
        answer = BeeClient.call_one(
            method=celaut_pb2_grpc.GatewayStub(self.channel).LocateShare,
            input=[ref.network_share.to_request(), celaut.Client(client_id="c" * 32)],
            indices_serializer=rpc_input("LocateShare"),
            indices_parser=rpc_output("LocateShare"), timeout=60)
        self.assertTrue(answer.held)
        self.assertGreaterEqual(self.counts["sent"], whole)

    def test_a_request_that_is_not_a_share_is_an_error_and_the_server_goes_on(self):
        ref = _ref(_service(), HDFS_CLUSTER="prod")
        self.join(ref)
        cycle = celaut.Descriptor()
        cycle.parts.add(ref=0)
        entry = celaut.Descriptor()
        entry.parts.add(ref=0)
        out_of_range = celaut.Descriptor()
        out_of_range.parts.add(ref=7)
        for why, bibliography, descriptor in (
                ("cycle", [entry], cycle),
                ("has 0 entries", [], out_of_range),
                ("no domain with a formal", [], celaut.Descriptor()),
        ):
            request = celaut.ShareLocationRequest(
                domain=celaut.Policy(descriptor=descriptor, value=b"name=hdfs"), name="x",
                bibliography=bibliography)
            share = _share()
            with self.subTest(why=why), patch.object(sf.NetworkShare, "to_request",
                                                     return_value=request):
                with self.assertRaisesRegex(grpc.RpcError, why):
                    self.ask(share)
        self.assertTrue(self.ask(ref.network_share))

    def test_the_client_side_asks_the_peer_with_the_share(self):
        ref = _ref(_service(), HDFS_CLUSTER="prod")
        self.join(ref)
        with patch("src.identity.grpc_transport.peer_channel", return_value=self.channel), \
                patch("src.manager.manager.get_client_id_on_other_peer", return_value="c" * 32):
            holders = sl.share_holders([ref], ["p1"], holds_locally=lambda key: False)
        self.assertEqual(holders, {ref.share_id: {"p1"}})


if __name__ == "__main__":
    unittest.main()
