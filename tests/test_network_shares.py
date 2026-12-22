"""Network shares (#268): a shared directory scoped by a Service.Network.

Two instances with no common parent share a directory when both declare the same
network and the same share. The network replaces the parent instance in the id,
the share has no owner, and a member runs on the node that already holds it.
"""
from tests import network_fixtures
from tests.config_bootstrap import load_example_config

load_example_config()

import copy
import hashlib
import importlib.util
import tempfile
import unittest
from types import SimpleNamespace
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.utils import descriptor_file, keyvalue, network_domain
    from tests.bibliography_helper import with_bibliography
    from tests.share_policies import add_share
    from src.utils import shared_filesystems as sf
    from src.manager import shares as ms
    from src.manager import share_location as sl
    from src.gateway.launcher import launch_service as launch

    _VF_PATH = Path(__file__).resolve().parents[1] / "src" / "virtualizers" / "microvm" / "virtiofs.py"
    _spec = importlib.util.spec_from_file_location("virtiofs_network_under_test", _VF_PATH)
    vf = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(vf)
except Exception as exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = exc
    celaut = keyvalue = sf = ms = sl = launch = vf = None


def _dir(name, xattrs=None):
    b = celaut.Service.Container.Filesystem.ItemBranch(name=name)
    b.filesystem.SetInParent()
    add_share(b, xattrs)
    return b


def _service(branches, networks=()):
    s = celaut.Service()
    fs = celaut.Service.Container.Filesystem()
    for b in branches:
        fs.branch.append(b)
    s.container.filesystem = fs.SerializeToString()
    for tags, formal in networks:
        for tag in tags:
            s.network.append(network_fixtures.network(tag, formal=formal or b""))
    return s


def _member(path="data", tag=None, env=None, network=0, networks=None, access=None):
    xattrs = {"share_network": str(network).encode()}
    if tag:
        xattrs["share_tag"] = tag.encode()
    if env:
        xattrs["share_env"] = env.encode()
    if access:
        xattrs["access"] = access.encode()
    if networks is None:
        networks = [(["hdfs"], b"cluster=${HDFS_CLUSTER}")]
    return _service([_dir(path, xattrs)], networks)


def _env(**values):
    return {k: v.encode() for k, v in values.items()}


def _config(**values):
    c = celaut.Configuration()
    for k, v in values.items():
        keyvalue.set_value(c.environment_variables, k, v.encode())
    return c


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DeclarationTests(unittest.TestCase):
    def test_share_network_is_a_declaration_of_its_own(self):
        [d] = sf.declarations_for_service(_member(tag="hdfs-data", env="HDFS_CLUSTER"))
        self.assertEqual(d.network, 0)
        self.assertFalse(d.shared)
        self.assertFalse(d.guest)
        self.assertEqual(d.share_name, "hdfs-data")

    def test_the_position_zero_is_a_network(self):
        # 0 is false in Python: a test of the truth of the position would lose it.
        service = _member(networks=[(["hdfs"], b"")])
        self.assertEqual([d.path for d in sf.network_dirs(service)], ["/data"])
        self.assertEqual(len(sf.network_refs(service, {})), 1)

    def test_it_cannot_be_combined_with_a_parent_share(self):
        for side in ("shared", "guest"):
            with self.subTest(side=side):
                service = _service(
                    [_dir("data", {"share_network": b"0", side: b"true"})],
                    [(["hdfs"], b"")],
                )
                # One share has one role: a share of a network is not also a share
                # with the parent.
                with self.assertRaisesRegex(
                        ValueError, f"only valid with role=network, got role={side}"):
                    sf.declarations_for_service(service)

    def test_the_network_must_be_a_position_of_the_service(self):
        for position in (1, 5):
            with self.subTest(position=position):
                service = _member(network=position, networks=[(["other"], b"")])
                with self.assertRaisesRegex(ValueError, "no network at that position"):
                    sf.declarations_for_service(service)

    def test_a_network_is_named_by_its_position_and_not_by_a_tag(self):
        for text in (b"hdfs", b"01", b"+1", b"-1", b" 1", b"1 ", b"1.0", b"", b"0x1",
                     b"\xd9\xa1", b"1" * 10):
            with self.subTest(text=text):
                service = _service(
                    [_dir("data", {"share_network": text})], [(["hdfs"], b""), (["b"], b"")])
                with self.assertRaises(ValueError):
                    sf.declarations_for_service(service)

    def test_tag_alone_names_a_share_when_it_carries_share_network(self):
        # share_tag without shared/guest is a typo, but not with share_network.
        sf.declarations_for_service(_member(tag="hdfs-data"))

    def test_two_directories_cannot_share_one_name_in_one_network(self):
        service = _service(
            [
                _dir("a", {"share_network": b"0", "share_tag": b"x"}),
                _dir("b", {"share_network": b"0", "share_tag": b"x"}),
            ],
            [(["hdfs"], b"")],
        )
        with self.assertRaisesRegex(ValueError, "both shared in network 0"):
            sf.declarations_for_service(service)

    def test_the_same_name_in_two_networks_is_two_shares(self):
        service = _service(
            [
                _dir("a", {"share_network": b"0", "share_tag": b"x"}),
                _dir("b", {"share_network": b"1", "share_tag": b"x"}),
            ],
            [(["hdfs"], b""), (["other"], b"")],
        )
        self.assertEqual(len(sf.declarations_for_service(service)), 2)

    def test_one_domain_at_two_positions_is_one_network_for_the_name(self):
        # The position is not in the id: the same domain twice and the same name twice
        # would be one share under two directories.
        service = _service(
            [
                _dir("a", {"share_network": b"0", "share_tag": b"x"}),
                _dir("b", {"share_network": b"1", "share_tag": b"x"}),
            ],
            [(["hdfs"], b""), (["hdfs"], b"")],
        )
        with self.assertRaisesRegex(ValueError, "networks with the same domain"):
            sf.declarations_for_service(service)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class IdentityTests(unittest.TestCase):
    def _id(self, service, **env):
        [ref] = sf.network_refs(service, _env(**env))
        return ref.share_id

    def test_two_services_in_one_network_derive_one_id(self):
        # Different services, mounted at different paths: one share.
        a = _member(path="data", tag="hdfs-data", env="HDFS_CLUSTER")
        b = _member(path="mnt", tag="hdfs-data", env="HDFS_CLUSTER", access="ro")
        self.assertEqual(
            self._id(a, HDFS_CLUSTER="prod"), self._id(b, HDFS_CLUSTER="prod")
        )

    def test_the_position_is_not_a_field_of_the_id(self):
        # Two services put the same network at two positions: the same share.
        hdfs = (["hdfs"], b"cluster=prod")
        first = _member(tag="x", network=0, networks=[hdfs, (["other"], b"")])
        second = _member(tag="x", network=2,
                         networks=[(["a"], b""), (["b"], b""), hdfs])
        self.assertEqual(self._id(first), self._id(second))

    def test_the_substituted_value_is_part_of_the_id(self):
        a = _member(tag="hdfs-data")
        self.assertNotEqual(
            self._id(a, HDFS_CLUSTER="prod"), self._id(a, HDFS_CLUSTER="test")
        )

    def test_a_value_and_no_value_are_two_shares(self):
        with_value = _member(tag="hdfs-data", networks=[(["hdfs"], b"cluster=prod")])
        without = _member(tag="hdfs-data", networks=[(["hdfs"], b"")])
        self.assertNotEqual(self._id(with_value), self._id(without))

    def test_the_formal_of_the_domain_is_part_of_the_id(self):
        # The same value under two kinds of domain is two networks.
        service = _member(tag="x", networks=[(["hdfs"], b"")])
        was = network_domain.kind_of(service.network[0])
        other = next(kind for kind in network_domain.KINDS if kind != was)
        before = self._id(service)
        service.network[0].domain.descriptor.CopyFrom(network_domain.kind_descriptor(other))
        self.assertNotEqual(before, self._id(service))

    def test_the_name_the_variable_and_its_value_are_part_of_the_id(self):
        base = _member(tag="x", env="HDFS_CLUSTER")
        self.assertNotEqual(self._id(base, HDFS_CLUSTER="p"),
                            self._id(_member(tag="y", env="HDFS_CLUSTER"), HDFS_CLUSTER="p"))
        self.assertNotEqual(self._id(base, HDFS_CLUSTER="p"),
                            self._id(_member(tag="x"), HDFS_CLUSTER="p"))

    def test_the_id_is_the_digest_that_the_formal_says(self):
        # `share_id.network` of the formal of `share`, calculated here with no code of the node:
        # SHA-256 over the fields, each as its length in 4 bytes big-endian and its bytes.
        service = _member(tag="hdfs-data", env="DATASET",
                          networks=[(["hdfs"], b"cluster=${HDFS_CLUSTER}")])
        network = service.network[0]
        domain_formal = descriptor_file.formal_text(
            network.domain.descriptor, descriptor_file.bibliography_of(service))
        value = bytes(network.domain.value).replace(b"${HDFS_CLUSTER}", b"prod")
        fields = [b"network", domain_formal, value, b"hdfs-data", b"DATASET", b"photos"]
        material = b"".join(len(field).to_bytes(4, "big") + field for field in fields)
        expected = hashlib.sha256(material).hexdigest()
        self.assertEqual(self._id(service, HDFS_CLUSTER="prod", DATASET="photos"), expected)

    def _ref_of(self, service, position, **env):
        declaration = sf.SharedDir(path="/data", shared=False, guest=False, access="rw",
                                   tag="x", network=position)
        return sf.network_share_ref(service, declaration, _env(**env)).share_id

    def test_the_id_is_the_same_in_catalog_form_and_with_a_bibliography(self):
        # Another node receives the service with its own bibliography: the references of the
        # formal of the domain are indexes of that list, and the id of the share must not
        # depend on them (the id names the directory of the share).
        networks = [(["hdfs"], b"cluster=${HDFS_CLUSTER}")]
        catalog = _member(tag="x", networks=networks)
        wire = copy.deepcopy(catalog)
        with_bibliography(wire)
        self.assertTrue(len(wire.bibliography))
        self.assertEqual(self._ref_of(catalog, 0, HDFS_CLUSTER="prod"),
                         self._ref_of(wire, 0, HDFS_CLUSTER="prod"))

    def test_the_id_does_not_depend_on_the_order_of_the_bibliography(self):
        # The same two networks in two orders, each with its bibliography: the position
        # changes, the domain does not.
        host = (["example.com"], b"")
        name = (["hdfs"], b"cluster=prod")
        first = with_bibliography(_member(tag="x", network=1, networks=[host, name]))
        second = with_bibliography(_member(tag="x", network=0, networks=[name, host]))
        self.assertEqual(self._ref_of(first, 1), self._ref_of(second, 0))
        self.assertEqual(self._ref_of(first, 1), self._ref_of(_member(tag="x", networks=[name]), 0))

    def test_the_value_of_the_variable_is_read_as_bytes(self):
        service = _member(tag="x", env="DATASET", networks=[(["hdfs"], b"")])
        [ref] = sf.network_refs(service, {"DATASET": b"\xff\xfe"})
        fields = [b"network", descriptor_file.formal_text(
            service.network[0].domain.descriptor, descriptor_file.bibliography_of(service)),
            bytes(service.network[0].domain.value), b"x", b"DATASET", b"\xff\xfe"]
        material = b"".join(len(f).to_bytes(4, "big") + f for f in fields)
        self.assertEqual(ref.share_id, hashlib.sha256(material).hexdigest())

    def test_a_network_id_never_equals_a_parent_id(self):
        # Domain-separated: whatever a parent id and a name are called.
        self.assertNotEqual(
            sf.share_id("hdfs", "x"), sf.network_share_id(b"", b"", "x")
        )

    def test_an_unanswered_template_refuses_the_share(self):
        with self.assertRaises(sf.UnresolvedNetworkShare):
            sf.network_refs(_member(tag="x"), {})

    def test_the_ref_names_its_network(self):
        [ref] = sf.network_refs(_member(tag="x"), _env(HDFS_CLUSTER="prod"))
        self.assertEqual(ref.network, 0)
        self.assertIn("network 0", ref.describe())

    def test_the_wire_id_is_the_type_and_the_digest(self):
        digest = "ab" * 32
        wire = sf.share_wire_id(digest)
        self.assertEqual(wire, f"{sf.SHARE_ID_TYPE}:{digest}")
        self.assertEqual(sf.digest_of_wire_id(wire), digest)
        # The type is the digest of the empty input with this algorithm.
        self.assertEqual(sf.SHARE_ID_TYPE, hashlib.sha256(b"").hexdigest())

    def test_the_node_knows_the_algorithms_that_it_uses_for_ids(self):
        # The type of each is the digest of the empty input (rule 3.9).
        self.assertEqual(len(sf.HASHES), 3)
        self.assertEqual(set(sf.HASHES), {
            hashlib.blake2b(b"", digest_size=32).hexdigest(),
            hashlib.sha256(b"").hexdigest(),
            hashlib.sha3_256(b"").hexdigest(),
        })
        self.assertIn(sf.SHARE_ID_TYPE, sf.HASHES)

    def test_one_share_has_a_digest_under_each_algorithm(self):
        [ref] = sf.network_refs(_member(tag="x"), _env(HDFS_CLUSTER="prod"))
        self.assertEqual(set(ref.ids), set(sf.HASHES))
        self.assertEqual(ref.ids[sf.SHARE_ID_TYPE], ref.share_id)
        self.assertEqual(len(set(ref.ids.values())), 3)
        # The same fields with another hash, calculated here with no code of the node.
        service = _member(tag="x")
        network = service.network[0]
        fields = [b"network", descriptor_file.formal_text(
            network.domain.descriptor, descriptor_file.bibliography_of(service)),
            bytes(network.domain.value).replace(b"${HDFS_CLUSTER}", b"prod"), b"x", b"", b""]
        material = b"".join(len(f).to_bytes(4, "big") + f for f in fields)
        self.assertEqual(ref.ids[hashlib.blake2b(b"", digest_size=32).hexdigest()],
                         hashlib.blake2b(material, digest_size=32).hexdigest())
        self.assertEqual(ref.ids[hashlib.sha3_256(b"").hexdigest()],
                         hashlib.sha3_256(material).hexdigest())

    def test_an_id_of_each_known_algorithm_is_asked_with_its_own_type(self):
        asked = []

        def holds(kind, digest):
            asked.append((kind, digest))
            return True

        for kind, algorithm in sf.HASHES.items():
            digest = algorithm(b"share").hexdigest()
            self.assertTrue(sf.held_by_wire_id(f"{kind}:{digest}", holds))
            self.assertEqual(asked[-1], (kind, digest))
        self.assertEqual(len(asked), 3)

    def test_an_id_of_another_algorithm_is_a_share_that_this_node_cannot_hold(self):
        digest = "ab" * 32
        asked = []

        def holds(kind, value):
            asked.append((kind, value))
            return True

        for other in (f"{'0' * 64}:{digest}", f"abcd:{digest}", f"{'1' * 128}:{'2' * 128}"):
            with self.subTest(other=other):
                self.assertFalse(sf.held_by_wire_id(other, holds))
        # A known type with a digest of another length is not an id of that algorithm.
        for short in (digest[:-2], digest + "00"):
            with self.subTest(short=short):
                self.assertFalse(sf.held_by_wire_id(f"{sf.SHARE_ID_TYPE}:{short}", holds))
        # The node did not look for any of them.
        self.assertEqual(asked, [])

    def test_an_id_that_is_not_an_id_is_an_error(self):
        for text in ("", ":", "ab" * 32, f"{sf.SHARE_ID_TYPE}:", f":{'ab' * 32}",
                     f"{sf.SHARE_ID_TYPE}:{'AB' * 32}", f"{sf.SHARE_ID_TYPE}:xyz",
                     f"{sf.SHARE_ID_TYPE}:{'a' * 300}", f"{sf.SHARE_ID_TYPE}:a:b"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    sf.held_by_wire_id(text, lambda kind, digest: True)

    def test_an_id_that_is_not_of_this_algorithm_is_refused(self):
        digest = "ab" * 32
        for text in (digest, f"{'0' * 64}:{digest}", f"{sf.SHARE_ID_TYPE}:{digest.upper()}",
                     f"{sf.SHARE_ID_TYPE}:{digest[:-1]}", f"{sf.SHARE_ID_TYPE}:{digest}0",
                     f"{sf.SHARE_ID_TYPE.upper()}:{digest}", "", ":"):
            with self.subTest(text=text):
                self.assertIsNone(sf.digest_of_wire_id(text))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class AuthorizationTests(unittest.TestCase):
    def test_a_top_level_member_is_granted_without_any_exporter(self):
        with patch.object(ms.sc, "internal_instance_exists", return_value=False):
            refs = ms.authorize_network_shares(
                _member(tag="x"), "client-1", _config(HDFS_CLUSTER="prod")
            )
        self.assertEqual(len(refs), 1)

    def test_an_incomplete_formal_is_a_refusal(self):
        with self.assertRaisesRegex(ms.ShareAuthorizationError, "HDFS_CLUSTER"):
            ms.authorize_network_shares(_member(tag="x"), "client-1", _config())

    def test_an_ancestor_without_the_network_refuses_the_share(self):
        from src.manager import networks
        with patch.object(ms.sc, "internal_instance_exists", return_value=True), \
             patch.object(networks, "filter_networks_with_ancestors", return_value=[]):
            with self.assertRaisesRegex(ms.ShareAuthorizationError, "ancestor"):
                ms.authorize_network_shares(
                    _member(tag="x"), "vm-parent", _config(HDFS_CLUSTER="prod")
                )

    def test_an_ancestor_with_the_network_grants_it(self):
        from src.manager import networks
        with patch.object(ms.sc, "internal_instance_exists", return_value=True), \
             patch.object(
                 networks, "filter_networks_with_ancestors",
                 side_effect=lambda networks, father_id, bibliography=None: networks,
             ):
            refs = ms.authorize_network_shares(
                _member(tag="x"), "vm-parent", _config(HDFS_CLUSTER="prod")
            )
        self.assertEqual(len(refs), 1)

    def test_no_network_share_costs_nothing(self):
        self.assertEqual(ms.authorize_network_shares(celaut.Service(), "c", None), [])


def _ref(share_id, path="/data", readonly=False):
    return sf.ShareRef(share_id=share_id, name="data", env="", discriminator="",
                       path=path, readonly=readonly, network=0)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class BackendTests(unittest.TestCase):
    def _kwargs(self, base, sock, seeded):
        def fake_seed(mount, dest):
            seeded.append(mount.guest_path)
            (Path(dest) / "packaged.txt").write_text(mount.guest_path)

        return dict(
            base_dir=base, socket_dir=sock, virtiofsd_binary="virtiofsd",
            spawn_fn=lambda cmd, log_path: 1, pid_alive_fn=lambda pid: False,
            seed_fn=fake_seed,
        )

    def test_the_first_member_seeds_it_and_no_one_owns_it(self):
        with tempfile.TemporaryDirectory() as base, tempfile.TemporaryDirectory() as sock:
            sid = "1" * 64
            seeded = []
            kwargs = self._kwargs(base, sock, seeded)
            first = vf.mount_for(_ref(sid, "/data"), base, exported=False, network=True)
            second = vf.mount_for(_ref(sid, "/mnt"), base, exported=False, network=True)
            vf.ensure_share_backend(first, "vm-a", **kwargs)
            vf.ensure_share_backend(second, "vm-b", **kwargs)
            self.assertEqual(seeded, ["/data"])
            state = vf.load_share_state(base, sid)
            self.assertNotIn("owner", state)
            self.assertTrue(state["network"])
            self.assertTrue(vf.holds_network_share(base, sid))

    def test_it_ends_with_its_last_member_not_its_first(self):
        with tempfile.TemporaryDirectory() as base, tempfile.TemporaryDirectory() as sock:
            sid = "2" * 64
            kwargs = self._kwargs(base, sock, [])
            states = {}
            for vm in ("vm-a", "vm-b"):
                mount = vf.mount_for(_ref(sid), base, exported=False, network=True)
                states[vm] = [vf.ensure_share_backend(mount, vm, **kwargs)]
            kill = dict(base_dir=base, kill_fn=lambda pid: None)

            vf.teardown_virtiofs_for_vm("vm-a", states["vm-a"], **kill)
            self.assertTrue(vf.shared_dir(base, sid).is_dir())
            self.assertTrue(vf.holds_network_share(base, sid))

            vf.teardown_virtiofs_for_vm("vm-b", states["vm-b"], **kill)
            self.assertFalse(vf.share_state_dir(base, sid).exists())
            self.assertFalse(vf.holds_network_share(base, sid))

    def test_a_failed_seed_leaves_nothing_for_the_next_member(self):
        with tempfile.TemporaryDirectory() as base, tempfile.TemporaryDirectory() as sock:
            sid = "3" * 64
            mount = vf.mount_for(_ref(sid), base, exported=False, network=True)

            def broken_seed(mount, dest):
                (Path(dest) / "half").write_text("x")
                raise RuntimeError("debugfs failed")

            with self.assertRaises(RuntimeError):
                vf.ensure_share_backend(
                    mount, "vm-a", base_dir=base, socket_dir=sock,
                    virtiofsd_binary="virtiofsd", spawn_fn=lambda c, l: 1,
                    pid_alive_fn=lambda pid: False, seed_fn=broken_seed,
                )
            self.assertFalse(vf.share_state_dir(base, sid).exists())

    def test_a_share_is_held_under_the_digest_of_each_algorithm(self):
        with tempfile.TemporaryDirectory() as base, tempfile.TemporaryDirectory() as sock:
            primary, blake, sha3 = "a" * 64, "b" * 64, "c" * 64
            ref = sf.ShareRef(share_id=primary, name="data", env="", discriminator="",
                              path="/data", readonly=False, network=0,
                              ids={sf.SHARE_ID_TYPE: primary, "blake": blake, "sha3": sha3})
            mount = vf.mount_for(ref, base, exported=False, network=True)
            held = lambda kind, digest: vf.holds_network_share_by_id(
                base, kind, digest, sf.SHARE_ID_TYPE)
            self.assertFalse(held(sf.SHARE_ID_TYPE, primary))
            vf.ensure_share_backend(mount, "vm-a", **self._kwargs(base, sock, []))
            self.assertTrue(held(sf.SHARE_ID_TYPE, primary))
            self.assertTrue(held("blake", blake))
            self.assertTrue(held("sha3", sha3))
            # A digest of another share, or of another algorithm, is not this share.
            self.assertFalse(held("blake", sha3))
            self.assertFalse(held("sha3", blake))
            self.assertFalse(held("other", blake))
            vf.teardown_virtiofs_for_vm("vm-a", [vf.ensure_share_backend(
                mount, "vm-a", **self._kwargs(base, sock, []))],
                base_dir=base, kill_fn=lambda pid: None)
            self.assertFalse(held("blake", blake))

    def test_a_parent_share_is_never_reported_as_held(self):
        with tempfile.TemporaryDirectory() as base, tempfile.TemporaryDirectory() as sock:
            sid = "4" * 64
            mount = vf.mount_for(_ref(sid), base, exported=True)
            vf.ensure_share_backend(mount, "vm-parent", **self._kwargs(base, sock, []))
            self.assertFalse(vf.holds_network_share(base, sid))

    def test_a_read_only_image_mounts_every_share_read_only(self):
        for kwargs in ({"exported": True}, {"exported": False}, {"exported": False, "network": True}):
            mount = vf.mount_for(
                _ref("6" * 64, readonly=False), "/b", read_only_image=True, **kwargs
            )
            self.assertTrue(mount.readonly, kwargs)

    def test_a_writable_image_still_exports_read_write(self):
        mount = vf.mount_for(_ref("6" * 64, readonly=True), "/b", exported=True)
        self.assertFalse(mount.readonly)

    def test_a_member_keeps_the_mode_it_declared(self):
        mount = vf.mount_for(_ref("5" * 64, readonly=True), "/b", exported=False, network=True)
        self.assertTrue(mount.readonly)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PlacementTests(unittest.TestCase):
    A, B = _ref("a" * 64) if sf else None, _ref("b" * 64) if sf else None

    def _where(self, refs, local=(), peers=None):
        peers = peers or {}
        holders = sl.share_holders(
            refs, list(peers),
            holds_locally=lambda sid: sid in local,
            ask_peer=lambda peer, ref: ref.share_id in peers[peer],
        )
        return sl.placement(refs, holders)

    def test_a_share_nobody_holds_is_placed_freely(self):
        self.assertEqual(self._where([self.A], peers={"p1": set()}), [])

    def test_a_share_this_node_holds_runs_here(self):
        self.assertEqual(self._where([self.A], local={self.A.share_id}), [sl.LOCAL])

    def test_a_share_a_peer_holds_runs_on_that_peer(self):
        self.assertEqual(
            self._where([self.A], peers={"p1": set(), "p2": {self.A.share_id}}), ["p2"]
        )

    def test_two_shares_on_two_nodes_are_a_conflict(self):
        with self.assertRaisesRegex(sl.ShareLocationConflict, "different nodes"):
            self._where(
                [self.A, self.B],
                local={self.A.share_id},
                peers={"p1": {self.B.share_id}},
            )

    def test_one_share_on_two_nodes_offers_both_as_candidates(self):
        with patch.object(sl.log, "LOGGER") as logger:
            where = self._where(
                [self.A], local={self.A.share_id}, peers={"p1": {self.A.share_id}}
            )
        self.assertEqual(where, [sl.LOCAL, "p1"])
        self.assertIn("more than one node", logger.call_args.args[0])

    def test_a_split_share_is_narrowed_by_the_other_shares(self):
        where = self._where(
            [self.A, self.B],
            local={self.A.share_id},
            peers={"p1": {self.A.share_id, self.B.share_id}},
        )
        self.assertEqual(where, ["p1"])

    def test_a_peer_that_cannot_answer_is_taken_as_not_holding_it(self):
        holders = sl.share_holders(
            [self.A], ["p1"], holds_locally=lambda sid: False,
            ask_peer=lambda peer, ref: None,
        )
        self.assertEqual(sl.placement([self.A], holders), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LaunchPlacementTests(unittest.TestCase):
    def _launch(self, share_nodes, candidates):
        service = celaut.Service()
        cost = celaut.EstimatedCost(cost=launch.to_amount(1))
        patches = {
            "authorize_shares": None,
            "authorize_network_shares": [object()],
            "locate_network_shares": share_nodes,
            "declarations_for_service": [],
            "spend_mu": True,
            "enforce_network_policy": None,
            "evaluate_possible_environment_workloads": None,
            "_detect_local_preflight_failure": None,
            "descends_from_dev_client": True,
            "get_arch_tag": "amd64",
            "default_balance_mu": 1,
            # Pricing is not tested here: what funds a start has its own tests (#563).
            "_funding_failure": None,
            "_delegation_terms": (0, 0),
            "_own_price": cost,
        }
        with ExitStack() as stack:
            for name, value in patches.items():
                stack.enter_context(patch.object(launch, name, return_value=value))
            for target, name, value in (
                (launch.activity_window, "is_open", True),
                (launch.sc, "pop_forced_execution_peer", None),
                (launch.sc, "internal_instance_exists", False),
                (launch.demand_history, "record_admission", None),
                (launch.demand_history, "record_refusal", None),
            ):
                stack.enter_context(patch.object(target, name, return_value=value))
            balancer = stack.enter_context(patch.object(launch, "execution_balancer"))
            local = stack.enter_context(
                patch.object(launch, "local_execution",
                             return_value=SimpleNamespace(token="local-instance", instance=None))
            )
            delegate = stack.enter_context(
                patch.object(launch, "delegate_execution",
                             return_value=SimpleNamespace(token="peer-instance", instance=None))
            )
            balancer.return_value = iter([(peer, cost) for peer in candidates])
            try:
                result = launch.launch_service(
                    service=service, metadata=registry_pb2.Metadata(),
                    configuration=celaut.Configuration(), father_id="client-1",
                    father_ip="10.0.0.1", service_id="svc",
                )
            except Exception as e:  # noqa: BLE001
                result = e
            return result, local, delegate

    def test_a_member_runs_on_the_peer_that_holds_the_share(self):
        result, local, delegate = self._launch(["p2"], ["local", "p1", "p2"])
        self.assertEqual(getattr(result, "token", result), "peer-instance")
        local.assert_not_called()
        self.assertEqual(delegate.call_args.kwargs["peer"], "p2")

    def test_a_member_runs_here_when_this_node_holds_it(self):
        result, local, delegate = self._launch([sl.LOCAL], ["p1", "local"])
        self.assertEqual(getattr(result, "token", result), "local-instance")
        delegate.assert_not_called()

    def test_a_share_nobody_holds_takes_the_cheapest_candidate(self):
        result, _local, delegate = self._launch([], ["p1", "local"])
        self.assertEqual(getattr(result, "token", result), "peer-instance")
        self.assertEqual(delegate.call_args.kwargs["peer"], "p1")

    def test_a_split_share_lets_the_balancer_choose_between_its_holders(self):
        result, local, delegate = self._launch(["p1", "p2"], ["local", "p2", "p1"])
        self.assertEqual(getattr(result, "token", result), "peer-instance")
        local.assert_not_called()
        self.assertEqual(delegate.call_args.kwargs["peer"], "p2")

    def test_the_holder_not_offered_by_the_balancer_fails_with_the_reason(self):
        result, local, delegate = self._launch(["p9"], ["local", "p1"])
        self.assertIsInstance(result, Exception)
        self.assertIn("held on p9", str(result))
        local.assert_not_called()
        delegate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
