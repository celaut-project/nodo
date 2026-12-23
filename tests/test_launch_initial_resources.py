"""The ConfigurationFile of a launch gives the resources that the node gave (issue #810).

Each test runs ``execute`` of a backend up to the first call after the cgroup limits. No
hypervisor starts: the tests compare the file in the runtime directory with the arguments
of the hypervisor, the limits of the cgroup and the row.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.virtualizers.ch import execute as ch_execute  # noqa: E402
from src.virtualizers.microvm import launch_spec, limits  # noqa: E402
from src.virtualizers.microvm.errors import MicroVMError  # noqa: E402
from src.virtualizers.qemu import execute as qemu_execute  # noqa: E402

MIB = 1024 ** 2
IMAGE_BYTES = 3 * MIB
ARCH = "linux/amd64"
BACKENDS = (ch_execute, qemu_execute)


class _Stop(Exception):
    """Ends the launch when the test has all the values."""


def _resources(at_most_mem=0, **at_init):
    resources = registry_pb2.Resources(at_init=registry_pb2.Sysresources(**at_init))
    if at_most_mem:
        resources.at_most.mem_limit = at_most_mem
    return resources


class LaunchInitialResourcesTest(unittest.TestCase):
    def _launch(self, module, resources, revive=False, bundle_dir=None):
        """Run ``execute`` and return what each consumer of the resources got."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        runtime_dir = root / "vm"
        for name in ("kernel", "initramfs"):
            (root / name).touch()
        with open(root / "image", "wb") as f:
            f.truncate(IMAGE_BYTES)
        if revive:
            runtime_dir.mkdir()
            (runtime_dir / "rootfs.ext4").write_bytes(b"disk")
        bundle = {"arch": ARCH, "rootfs_path": str(root / "image"), "rootfs_format": "ext4",
                  "kernel_path": str(root / "kernel"), "initramfs_path": str(root / "initramfs")}
        got = SimpleNamespace(file=None)

        def register(_id, _ip, resolved):
            # The failure path removes the directory, so read the file here.
            if not revive:
                got.file = celaut.ConfigurationFile()
                got.file.ParseFromString((runtime_dir / "__config__").read_bytes())
            got.row = registry_pb2.Sysresources()
            got.row.CopyFrom(resolved)

        def settle(**kwargs):
            got.balloon = kwargs["target_bytes"]
            raise _Stop

        process = mock.Mock(pid=1)
        # Alive for the health check, and gone for the failure path.
        process.poll.side_effect = [None] + [0] * 10
        network = mock.Mock(NETWORK_BRIDGE_NAME="br", GUEST_NET_DEVICE="eth0")
        network.deterministic_ip_and_mac.return_value = ("192.168.200.7", "02:00:00:00:00:01")
        network.preflight.return_value.netmask = "255.255.255.0"
        network.ready_timeout_seconds.return_value = 1
        network.guest_ip_cmdline_token.return_value = "ip="
        if module is ch_execute:
            network.wait_guest_network_ready.side_effect = _Stop
            own = {"_resolve_ch_binary": mock.Mock(return_value="ch"),
                   "_api_socket_path": mock.Mock(return_value=root / "api.sock"),
                   "_resolve_ch_stream_args": mock.Mock(return_value=([], None)),
                   "vm_remove_vm_rules": mock.Mock(),
                   "CONSERVE_RUNTIME_DIR_ON_FAILURE": False}
        else:
            own = {"qemu_system_binary": mock.Mock(return_value="qemu"),
                   "qemu_kernel_path": mock.Mock(return_value=None),
                   "qemu_initramfs_path": mock.Mock(return_value=None),
                   "_qmp_socket_path": mock.Mock(return_value=root / "qmp.sock"),
                   "settle_boot_balloon": settle}

        rootfs = mock.Mock(wraps=module.rootfs)
        rootfs.build_network_resolution = mock.Mock(return_value=[])
        rootfs.service_uses_gateway = mock.Mock(return_value=False)
        rootfs.GuestMetadata = mock.Mock()
        rootfs.GuestMetadata.return_value.finalize.return_value = None
        spec = (SimpleNamespace(assigment_ports={}, by_local=True, network_resolution=[],
                                shares=[]), None)
        patches = [
            mock.patch.multiple(
                module, network=network, rootfs=rootfs, log=mock.Mock(),
                ensure_private_dir=mock.Mock(),
                materialize_shares=mock.Mock(return_value=module.NO_SHARES),
                restore_shares=mock.Mock(return_value=module.NO_SHARES),
                release_shares=mock.Mock(), share_bytes=mock.Mock(return_value=0),
                leave_delegated_base=mock.Mock(),
                without_capabilities=lambda args, binary: (args, binary),
                save_booting_state=mock.Mock(), delete_runtime_state=mock.Mock(),
                ensure_vm_cgroup=mock.Mock(return_value=root / "cgroup"),
                apply_memory_limit=mock.DEFAULT, apply_cpu_limit=mock.DEFAULT, **own),
            mock.patch.object(module.paths, "runtime_vm_dir", return_value=runtime_dir),
            mock.patch.multiple(
                module.microvm_bundle,
                resolve_service_arch=mock.Mock(return_value=ARCH),
                # With ``bundle_dir``, the bundle of a real build is read by the node.
                load_bundle=(module.microvm_bundle.load_bundle if bundle_dir
                             else mock.Mock(return_value=bundle)),
                validate_custom_initramfs=mock.Mock(),
                validate_entrypoint_strict=mock.Mock(return_value="/run")),
            mock.patch.multiple(launch_spec, record_launch=mock.Mock(),
                                load_for_revive=mock.Mock(return_value=spec)),
            mock.patch("src.virtualizers.firewall.remove_vm_rules"),
            mock.patch.object(module.subprocess, "Popen", return_value=process),
            mock.patch.object(module.time, "sleep"),
            # After the first patch, whose mocks the test reads.
            mock.patch.object(module.paths, "bundle_dir", return_value=bundle_dir),
        ]
        started = []
        for p in patches:
            started.append(p.start())
            self.addCleanup(p.stop)

        with self.assertRaises(MicroVMError) as failure:
            module.execute(
                assigment_ports=None, by_local=True, service_id="svc", service=celaut.Service(),
                config=None, system_resources=resources, father_id="father",
                register_instance=register, revive_id="vm" if revive else None)
        self.assertIsInstance(failure.exception.__cause__, _Stop)

        got.memory_limit = started[0]["apply_memory_limit"].call_args.kwargs["mem_limit"]
        got.cpu_limit = started[0]["apply_cpu_limit"].call_args.kwargs
        got.command = " ".join(module.subprocess.Popen.call_args.args[0])
        for p in reversed(patches):
            p.stop()
        return got

    def _check_file(self, resources, expected):
        """Each backend gives the ``[cpu, memory, disk]`` values ``expected`` in the file."""
        for module in BACKENDS:
            with self.subTest(module=module.__name__):
                got = self._launch(module, resources)
                self.assertEqual([q.value for q in got.file.initial_resources], expected)

    def test_memory_below_the_minimum_gives_the_minimum(self):
        self._check_file(_resources(mem_limit=50 * MIB), [1000, 134217728, IMAGE_BYTES])

    def test_no_resources_give_the_default_values(self):
        self._check_file(
            registry_pb2.Resources(), [1000, limits.DEFAULT_MEM_MIB * MIB, IMAGE_BYTES])

    def test_more_than_the_minimum_gives_the_declared_cpu_and_memory(self):
        # The node does not give the declared disk here, but the size of the image.
        declared = _resources(
            mem_limit=512 * MIB, cpu_quota=150_000, cpu_period=100_000, disk_space=MIB)
        self._check_file(declared, [1500, 512 * MIB, IMAGE_BYTES])

    def test_the_file_agrees_with_the_machine_the_cgroup_and_the_row(self):
        for resources in (_resources(mem_limit=50 * MIB), registry_pb2.Resources(),
                          _resources(mem_limit=512 * MIB, cpu_quota=250_000, cpu_period=100_000)):
            for module in BACKENDS:
                with self.subTest(module=module.__name__, resources=resources):
                    got = self._launch(module, resources)
                    cpu, memory, disk = [q.value for q in got.file.initial_resources]
                    boot = limits.guest_boot_memory_bytes(memory, arch=ARCH)

                    self.assertEqual(got.row.mem_limit, memory)
                    self.assertEqual(got.row.disk_space, disk)
                    self.assertEqual(got.row.cpu_quota * 1000 // got.row.cpu_period, cpu)
                    self.assertEqual(got.memory_limit, boot)
                    self.assertEqual(
                        got.cpu_limit["cpu_quota"] * 1000 // got.cpu_limit["cpu_period"], cpu)
                    vcpus = -(-cpu // 1000)
                    mib = -(-boot // MIB)
                    self.assertRegex(got.command, rf"(--cpus boot=|-smp ){vcpus}\b")
                    self.assertRegex(got.command, rf"(--memory size=|-m ){mib}\D")

    def test_qemu_gives_the_start_memory_and_not_the_ceiling(self):
        got = self._launch(qemu_execute, _resources(at_most_mem=1024 * MIB, mem_limit=50 * MIB))

        memory = got.file.initial_resources[1].value
        reserve = got.memory_limit - 1024 * MIB
        self.assertEqual(memory, 134217728)
        self.assertEqual(got.balloon, memory + reserve)

    def test_a_revive_gets_the_same_resources(self):
        for module in BACKENDS:
            with self.subTest(module=module.__name__):
                got = self._launch(module, _resources(mem_limit=50 * MIB), revive=True)
                self.assertEqual(got.row.mem_limit, 134217728)
                self.assertEqual(got.cpu_limit["cpu_quota"], 100_000)


if __name__ == "__main__":
    unittest.main()
