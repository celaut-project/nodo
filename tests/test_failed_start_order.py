"""A guest stops before its protections go (#949); a dead virtiofsd is named (#937)."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.manager import hibernation, manager
    from src.virtualizers import firewall as virtualizers_firewall
    from src.virtualizers.ch import execute as ch_execute
    from src.virtualizers.microvm import kill as microvm_kill
    from src.virtualizers.microvm import network, runtime_state, shares
    from src.virtualizers.microvm.errors import MicroVMError
    from src.virtualizers.qemu import execute as qemu_execute
    IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = exc


class _Hypervisor:
    """A hypervisor process that records what the node does to it."""

    pid = 4242
    returncode = None

    def __init__(self, events, stops=True):
        self.events, self.stops = events, stops

    def poll(self):
        return self.returncode

    def _signal(self, name):
        self.events.append(name)
        if self.stops:
            self.returncode = -9

    def terminate(self):
        self._signal("terminate")

    def kill(self):
        self._signal("kill")

    def wait(self, timeout=None):
        if self.returncode is None:
            raise subprocess.TimeoutExpired("hypervisor", timeout)
        self.events.append("gone")
        return self.returncode


def _dead_pid():
    child = subprocess.Popen([sys.executable, "-c", ""])
    child.wait()
    return child.pid


@unittest.skipIf(IMPORT_ERROR, f"imports unavailable: {IMPORT_ERROR}")
class _Start(unittest.TestCase):
    """A revive that fails after its guest runs: the shortest way to the failure path."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.events, self.states = [], {}
        self.mounts = []

    def patch(self, target, name, *args, **kwargs):
        patcher = mock.patch.object(target, name, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def note(self, what):
        return lambda *a, **k: self.events.append(what)

    def start(self, module, stops=True, ready=RuntimeError("no network")):
        runtime_dir = self.tmp / "vm"
        runtime_dir.mkdir(exist_ok=True)
        (self.tmp / "asset").write_bytes(b"")
        bundle = {"arch": "x86_64", "rootfs_path": "r", "kernel_path": str(self.tmp / "asset"),
                  "initramfs_path": str(self.tmp / "asset"), "rootfs_format": "ext4"}
        setup = shares.ShareSetup([], self.mounts, [])
        spec = mock.Mock(assigment_ports={}, by_local=True, network_resolution=[], shares=[])
        self.patch(module, "log")
        self.patch(module.paths, "runtime_vm_dir", return_value=runtime_dir)
        self.patch(module.paths, "cache_root", return_value=self.tmp)
        self.patch(module.network, "preflight")
        self.patch(module.microvm_bundle, "resolve_service_arch", return_value="x86_64")
        self.patch(module.microvm_bundle, "load_bundle", return_value=bundle)
        self.patch(module.microvm_bundle, "validate_custom_initramfs")
        self.patch(module.microvm_bundle, "validate_entrypoint_strict", return_value="/run")
        self.patch(module.network, "deterministic_ip_and_mac",
                   return_value=("192.168.200.7", "02:00:00:00:00:01"))
        self.patch(module, "ensure_private_dir")
        self.patch(module.launch_spec, "load_for_revive", return_value=(spec, None))
        self.patch(module, "restore_shares", return_value=setup)
        self.patch(module.network, "create_tap", return_value="tap0")
        self.patch(module.network, "configure_guest_firewall_policy")
        self.patch(module.network, "delete_tap", side_effect=self.note("tap"))
        self.patch(module.subprocess, "Popen", return_value=_Hypervisor(self.events, stops))
        self.patch(module, "leave_delegated_base")
        self.patch(module.time, "sleep")
        self.patch(module, "ensure_vm_cgroup")
        self.patch(module, "apply_memory_limit")
        self.patch(module, "apply_cpu_limit")
        self.patch(module.network, "replay_legacy_cleanup_rules")
        self.patch(module, "release_shares", side_effect=self.note("shares"))
        self.patch(module, "delete_runtime_state")
        self.patch(runtime_state, "save_runtime_state",
                   side_effect=lambda vm, state: self.states.__setitem__(vm, dict(state)))
        self.patch(runtime_state, "load_runtime_state",
                   side_effect=lambda vm: dict(self.states[vm]) if vm in self.states else None)
        if isinstance(ready, BaseException):
            self.patch(module.network, "wait_guest_network_ready", side_effect=ready)
        if module is ch_execute:
            self.patch(module, "_resolve_ch_binary", return_value="ch")
            self.patch(module, "_build_ch_process_args", return_value=["nodo-ch-vm"])
            self.patch(module, "without_capabilities", return_value=(["ch"], "ch"))
            self.patch(module.network, "log_host_network_probe")
            self.patch(module, "vm_remove_vm_rules", side_effect=self.note("rules"))
        else:
            self.patch(module, "qemu_system_binary", return_value="qemu")
            self.patch(module, "qemu_kernel_path", return_value=None)
            self.patch(module, "qemu_initramfs_path", return_value=None)
            self.patch(module, "build_qemu_command", return_value=["qemu"])
            self.patch(module, "_build_process_args", return_value=["nodo-qemu-vm"])
            self.patch(module, "without_capabilities", return_value=(["qemu"], "qemu"))
            self.patch(virtualizers_firewall, "remove_vm_rules", side_effect=self.note("rules"))
        with self.assertRaises(MicroVMError) as raised:
            module.execute(
                assigment_ports=None, by_local=True, service_id="svc", service=celaut.Service(),
                config=None, system_resources=registry_pb2.Resources(), father_id="father",
                revive_id="vm")
        return str(raised.exception)


class TheGuestStopsFirst(_Start):
    def check_order(self, module):
        self.start(module)
        self.assertEqual(self.events, ["terminate", "gone", "rules", "shares", "tap"])

    def test_ch(self):
        self.check_order(ch_execute)

    def test_qemu(self):
        self.check_order(qemu_execute)

    def check_stuck(self, module):
        message = self.start(module, stops=False)
        # Nothing that holds the guest is removed.
        self.assertEqual(self.events, ["terminate", "kill"])
        self.assertIn("no network", message)
        self.assertIn("did not stop", message)
        # The record stays, and the janitor does not take it for a launch in progress.
        self.assertEqual(self.states["vm"]["pid"], 4242)
        self.assertNotIn("booting", self.states["vm"])

    def test_ch_that_does_not_stop(self):
        self.check_stuck(ch_execute)

    def test_qemu_that_does_not_stop(self):
        self.check_stuck(qemu_execute)


class ADeadVirtiofsdIsNamed(_Start):
    def setUp(self):
        super().setUp()
        self.mounts = [{"share_id_hex": "a" * 64, "guest_path": "/data", "pid": _dead_pid()}]
        log = self.tmp / "virtiofsd.log"
        log.write_text("Failed to apply the child capabilities\n")
        self.patch(shares, "virtiofsd_log_path", return_value=log)
        self.patch(shares, "shared_fs_base_dir", return_value=self.tmp)
        self.patch(shares.paths, "cache_root", return_value=self.tmp)

    def check(self, module):
        message = self.start(module, ready=RuntimeError("Guest network did not become ready"))
        self.assertIn("virtiofsd for the share at /data stopped", message)
        self.assertIn("Failed to apply the child capabilities", message)

    def test_ch(self):
        self.check(ch_execute)

    def test_qemu(self):
        self.check(qemu_execute)

    def test_the_wait_for_the_guest_ends_at_once(self):
        self.patch(network, "run", side_effect=AssertionError("no ping"))
        self.patch(network.serial, "detect_initramfs_fatal", return_value=None)
        with self.assertRaisesRegex(MicroVMError, "child capabilities"):
            network.wait_guest_network_ready(
                log_prefix="", vm_ip="192.168.200.7", timeout_s=30, serial_log_path=None,
                check_host=lambda: shares.require_daemons_running("vm", self.mounts))

    def test_a_daemon_that_runs_is_not_reported(self):
        self.mounts[0]["pid"] = os.getpid()
        self.assertEqual(shares.stopped_daemons_report("vm", self.mounts), "")


@unittest.skipIf(IMPORT_ERROR, f"imports unavailable: {IMPORT_ERROR}")
class AStopWaitsForTheGuest(unittest.TestCase):
    def kill(self, matches, signal_error=None):
        events = []
        hypervisor = mock.MagicMock()
        hypervisor.log.side_effect = lambda _id, message: message
        hypervisor.control_socket.return_value = Path("/nonexistent/sock")
        answers = iter(matches)

        def pid_matches(**_):
            events.append("look")
            return next(answers, matches[-1])

        with mock.patch.object(microvm_kill, "load_runtime_state",
                               return_value={"pid": 4242, "tap": "tap0"}), \
                mock.patch.object(microvm_kill, "_runtime_dir", return_value=None), \
                mock.patch.object(microvm_kill, "pid_matches", side_effect=pid_matches), \
                mock.patch.object(microvm_kill.os, "kill", side_effect=signal_error), \
                mock.patch.object(microvm_kill, "STOP_TIMEOUT_S", 0.1, create=True), \
                mock.patch.object(microvm_kill, "_cleanup_vm_firewall_rules",
                                  side_effect=lambda **_: events.append("rules")), \
                mock.patch.object(microvm_kill, "_cleanup_tap"), \
                mock.patch.object(microvm_kill, "remove_vm_cgroup"), \
                mock.patch.object(microvm_kill, "delete_runtime_state",
                                  side_effect=lambda *_: events.append("state")):
            return microvm_kill.kill(hypervisor, "vm"), events

    def test_the_rules_go_after_the_process(self):
        stopped, events = self.kill([True, True, True, False])
        self.assertTrue(stopped)
        self.assertEqual(events, ["look"] * 4 + ["rules", "state"])

    def test_a_signal_that_fails_keeps_everything(self):
        stopped, events = self.kill([True], PermissionError("no"))
        self.assertFalse(stopped)
        self.assertEqual(events, ["look"])

    def test_a_process_that_stays_keeps_everything(self):
        stopped, events = self.kill([True])
        self.assertFalse(stopped)
        self.assertNotIn("rules", events)
        self.assertNotIn("state", events)


@unittest.skipIf(IMPORT_ERROR, f"imports unavailable: {IMPORT_ERROR}")
class TheRowWaitsForTheGuest(unittest.TestCase):
    """A stop that fails does not record that the instance stopped."""

    def test_it_is_not_suspended(self):
        with mock.patch.object(manager.sc, "internal_instance_exists", return_value=True), \
                mock.patch.object(manager, "kill", return_value=False), \
                mock.patch.object(manager.sc, "suspend_local_instance") as mark:
            self.assertFalse(manager.suspend_instance("a"))
        mark.assert_not_called()

    def test_it_is_not_hibernated(self):
        with mock.patch.object(hibernation.sc, "internal_instance_exists", return_value=True), \
                mock.patch.object(hibernation.sc, "is_local_instance_hibernated", return_value=False), \
                mock.patch.object(hibernation, "check_can_hibernate"), \
                mock.patch.object(hibernation, "kill", return_value=False), \
                mock.patch.object(hibernation.sc, "hibernate_local_instance") as mark, \
                self.assertRaises(hibernation.HibernationRefused):
            hibernation.hibernate_instance("a")
        mark.assert_not_called()

    def test_it_is_not_settled(self):
        with mock.patch.object(manager.sc, "internal_instance_exists", return_value=True), \
                mock.patch.object(manager.sc, "get_sys_req", return_value={"mem_limit": 0}), \
                mock.patch.object(manager, "IOBigData"), \
                mock.patch.object(manager, "kill", return_value=False), \
                mock.patch.object(manager.sc, "settle_stop") as settle:
            self.assertIsNone(manager._stop_instance("a", True, "father_stop"))
        settle.assert_not_called()


if __name__ == "__main__":
    unittest.main()
