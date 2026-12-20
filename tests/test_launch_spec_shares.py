"""The launch spec keeps the shares of a launch, so a revive can bring them up (issue #690)."""
import tempfile
import unittest
from pathlib import Path

from src.virtualizers.microvm import launch_spec
from src.virtualizers.microvm.shares import NO_SHARES, ShareSetup
from src.virtualizers.microvm.virtiofs import SharedMount


def _mount(exported=False, network=False):
    return SharedMount(share_id_hex="a" * 64, tag="vfs-aaaaaaaaaaaaaaaa", readonly=False,
                       guest_path="/data", host_dir="/base/a/shared", exported=exported,
                       external=False, network=network)


class LaunchSpecSharesTests(unittest.TestCase):
    def test_an_exporter_is_revivable_and_keeps_its_share(self):
        mount = _mount(exported=True)
        setup = ShareSetup([], [{"share_id_hex": "a" * 64}], ["a" * 64], [mount])
        with tempfile.TemporaryDirectory() as d:
            launch_spec.record_launch(Path(d), {}, True, [], setup)
            spec = launch_spec.read(Path(d))
        self.assertTrue(spec.revivable)
        self.assertEqual([SharedMount(**m) for m in spec.shares], [mount])

    def test_a_network_member_is_revivable(self):
        mount = _mount(network=True)
        setup = ShareSetup([], [{"share_id_hex": "a" * 64}], [], [mount])
        with tempfile.TemporaryDirectory() as d:
            launch_spec.record_launch(Path(d), {}, True, [], setup)
            self.assertTrue(launch_spec.read(Path(d)).revivable)
            self.assertEqual(len(launch_spec.spec_shares(Path(d))), 1)

    def test_a_network_member_keeps_the_digests_of_its_share(self):
        # A revived guest writes them again in the state of the share (LocateShare).
        mount = _mount(network=True)._replace(ids={"blake": "b" * 64, "sha3": "c" * 64})
        setup = ShareSetup([], [{"share_id_hex": "a" * 64}], [], [mount])
        with tempfile.TemporaryDirectory() as d:
            launch_spec.record_launch(Path(d), {}, True, [], setup)
            spec = launch_spec.read(Path(d))
        self.assertEqual([SharedMount(**m) for m in spec.shares], [mount])

    def test_an_instance_with_no_shares_has_none(self):
        with tempfile.TemporaryDirectory() as d:
            launch_spec.record_launch(Path(d), {}, True, [], NO_SHARES)
            self.assertEqual(launch_spec.spec_shares(Path(d)), [])

    def test_an_old_spec_without_revivable_stays_not_revivable(self):
        with tempfile.TemporaryDirectory() as d:
            launch_spec.spec_path(Path(d)).write_text('{"assigment_ports": {}, "revivable": false}')
            self.assertFalse(launch_spec.read(Path(d)).revivable)


class EndedSharesTests(unittest.TestCase):
    def test_only_a_guest_share_with_no_exporter_has_ended(self):
        from unittest import mock
        from src.virtualizers.microvm import shares, virtiofs
        guest = _mount()._replace(share_id_hex="b" * 64)
        alive = _mount()._replace(share_id_hex="c" * 64)
        member = _mount(network=True)._replace(share_id_hex="d" * 64)
        own = _mount(exported=True)._replace(share_id_hex="e" * 64)
        setup = ShareSetup([], [], [], [guest, alive, member, own])
        with tempfile.TemporaryDirectory() as cache:
            runtime = Path(cache) / "vm"
            runtime.mkdir()
            launch_spec.record_launch(runtime, {}, True, [], setup)
            base = Path(cache) / "base"
            virtiofs.reserve_share(str(base), alive._replace(exported=True), "exporter")
            with mock.patch.object(shares, "shared_fs_base_dir", return_value=base), \
                    mock.patch.object(shares.paths, "runtime_vm_dir", return_value=runtime):
                self.assertEqual(shares.ended_shares("vm"), ["b" * 64])


if __name__ == "__main__":
    unittest.main()
