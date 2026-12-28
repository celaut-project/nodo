"""``nodo doctor`` fails on a host that cannot make a tap device or run ``ping`` (#877).

Each command of the host is replaced: no device is made.
"""
import io
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest import mock

from src.commands import doctor

DENIED = "open: Permission denied"


class _Host:
    """The commands that doctor runs, and the devices that they leave."""

    def __init__(self, tap_error="", ping_error=""):
        self.tap_error, self.ping_error = tap_error, ping_error
        self.commands, self.devices = [], set()

    def run(self, command):
        self.commands.append(command)
        code, out, err = 0, "", ""
        if command[:3] == ["ip", "tuntap", "add"]:
            if self.tap_error:
                code, err = 1, self.tap_error
            else:
                self.devices.add(command[4])
        elif command[:3] == ["ip", "link", "del"]:
            self.devices.discard(command[3])
        elif "ping" in command:
            if self.ping_error:
                code, err = 2, self.ping_error
            else:
                out = "1 packets transmitted, 1 received"
        return subprocess.CompletedProcess(command, code, out, err)


class DoctorHostDeviceTests(unittest.TestCase):
    def _doctor(self, host, can_admin_network=True) -> str:
        """The output of ``doctor_command``, with every other check replaced."""
        output = io.StringIO()
        replaced = [
            mock.patch.object(doctor, name)
            for name in ("_doctor_kvm_checks", "_doctor_setpriv", "_doctor_cloud_hypervisor",
                         "_doctor_network_checks")
        ] + [
            mock.patch.object(doctor, "installed_service_user", return_value=""),
            mock.patch.object(doctor, "_running_as_root", return_value=True),
            mock.patch.object(doctor, "_render_service_template", return_value="[Service]\n"),
            mock.patch.object(doctor, "SERVICE_FILE_PATH", __file__),
            mock.patch.object(doctor.os.path, "exists", return_value=True),
            mock.patch("builtins.open", mock.mock_open(read_data="[Service]\n")),
            mock.patch.object(doctor, "can_admin_network", return_value=can_admin_network),
            mock.patch.object(doctor, "_run_quiet", side_effect=host.run),
            mock.patch.object(doctor.subprocess, "run", side_effect=AssertionError("a command")),
        ]
        for patcher in replaced:
            patcher.start()
        try:
            with redirect_stdout(output):
                doctor.doctor_command("/nonexistent")
        finally:
            for patcher in reversed(replaced):
                patcher.stop()
        return output.getvalue()

    def test_a_host_that_denies_the_tap_device_fails(self):
        host = _Host(tap_error=DENIED)

        output = self._doctor(host)

        self.assertIn("[FAIL] Cannot make a tap device", output)
        self.assertIn(DENIED, output)
        # Doctor removes only a device that it made.
        self.assertNotIn("del", [word for command in host.commands for word in command])

    def test_the_tap_device_is_removed(self):
        host = _Host()

        output = self._doctor(host)

        self.assertIn("[OK] A tap device can be made and removed.", output)
        self.assertEqual(host.devices, set())
        add = host.commands[0]
        self.assertEqual(add[:3], ["ip", "tuntap", "add"])
        self.assertLessEqual(len(add[4]), 15)  # IFNAMSIZ

    def test_without_cap_net_admin_the_tap_device_is_not_tested(self):
        host = _Host()

        output = self._doctor(host, can_admin_network=False)

        self.assertIn("[SKIP] Not tested: it needs CAP_NET_ADMIN", output)
        self.assertFalse([c for c in host.commands if c[0] == "ip"])

    def test_a_host_where_ping_cannot_run_fails(self):
        output = self._doctor(_Host(ping_error="ping: socket: Operation not permitted"))

        self.assertIn("[FAIL] ping cannot run on this host", output)
        self.assertIn("Operation not permitted", output)


if __name__ == "__main__":
    unittest.main()
