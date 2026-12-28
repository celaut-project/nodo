"""The exit code and the messages of a start that fails (#876, #880)."""
import io
import os
import runpy
import subprocess
import unittest
from concurrent import futures
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import grpc

from protos import celaut_pb2, celaut_pb2_grpc
from src.commands import execute as execute_cmd
from src.commands import force_execution as force_cmd
from src.utils.bee_client import BeeClient
from src.virtualizers.microvm import host, network
from src.virtualizers.microvm.errors import MicroVMError
from tests.own_process import in_own_process

NODO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nodo.py")
CAUSE = ("Unable to launch service svc: local: MicroVMError: Command failed (1): "
         "ip tuntap add dev tap0 -> stderr=open: Permission denied")


class _FailingGateway(celaut_pb2_grpc.GatewayServicer):
    def StartService(self, request_iterator, context):
        raise Exception(CAUSE)
        yield  # pragma: no cover


class FailedStartTests(unittest.TestCase):
    """A real gRPC call: the gateway raises, as it does when a launch fails."""

    def setUp(self):
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
        celaut_pb2_grpc.add_GatewayServicer_to_server(_FailingGateway(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, None)
        for target, name, value in (
            (execute_cmd, "local_channel", lambda: grpc.insecure_channel(f"127.0.0.1:{port}")),
            (execute_cmd, "inspect_service", lambda service: None),
            (execute_cmd, "resolve_service_hash", lambda service: "ab" * 32),
            (execute_cmd, "get_execute_client", lambda **_: "dev-1"),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_execute_gives_the_cause_and_says_that_it_failed(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            started = execute_cmd.execute("svc")

        self.assertIs(started, False)
        # The TUI shows the first line of stderr.
        self.assertEqual(err.getvalue().splitlines()[0], f"Reason: {CAUSE}")
        self.assertNotIn("Unknown error", out.getvalue())

    @in_own_process  # nodo.py changes the state of the process.
    def test_nodo_execute_ends_with_code_1(self):
        # The dispatcher is the top level of nodo.py, so run it. Its preparation of
        # directories and of the block store is replaced: no file of a node is used.
        with patch("sys.argv", ["nodo", "execute", "--no-input", "ab" * 32]), \
                patch("src.commands.onboarding.run", return_value=True), \
                patch("src.utils.descriptor_block_index.use"), \
                patch("bee_rpc.utils.modify_env"), \
                patch("os.makedirs"), patch("os.umask"), \
                patch("os._exit", side_effect=SystemExit) as exit_, \
                patch.object(execute_cmd, "execute", return_value=False), \
                redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                runpy.run_path(NODO, run_name="__main__")

        self.assertEqual(exit_.call_args.args, (1,))

    def test_force_execution_says_that_it_failed(self):
        with patch.object(force_cmd.sc, "peer_exists", return_value=True), \
                patch.object(force_cmd.sc, "set_forced_execution_peer"), \
                patch.object(force_cmd.sc, "pop_forced_execution_peer"), \
                patch.object(force_cmd, "resolve_service_hash", return_value="ab" * 32), \
                patch.object(force_cmd, "matching_payment_system"), \
                patch.object(force_cmd, "get_execute_client", return_value="dev-1"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            started = force_cmd.force_execution("peer-1", "svc")

        self.assertIs(started, False)
        self.assertIn(f"Reason: {CAUSE}", err.getvalue())

    @in_own_process  # nodo.py changes the state of the process.
    def test_nodo_force_execution_ends_with_code_1(self):
        with patch("sys.argv", ["nodo", "force_execution", "peer-1", "ab" * 32, "--no-input"]), \
                patch("src.commands.onboarding.run", return_value=True), \
                patch("src.utils.descriptor_block_index.use"), \
                patch("bee_rpc.utils.modify_env"), \
                patch("os.makedirs"), patch("os.umask"), \
                patch("os._exit", side_effect=SystemExit) as exit_, \
                patch.object(force_cmd, "force_execution", return_value=False), \
                redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                runpy.run_path(NODO, run_name="__main__")

        self.assertEqual(exit_.call_args.args, (1,))


def _result(command, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(command, returncode, stdout=stdout, stderr=stderr)


class SysctlCauseTests(unittest.TestCase):
    def _refused(self, *, read_only, net_admin, returncode=0):
        def run(command, check=True, **_):
            if "-w" in command:
                if returncode and check:
                    raise MicroVMError(f"Command failed ({returncode})")
                return _result(command, returncode, stderr="sysctl: permission denied on key")
            return _result(command, stdout="0\n")

        def statvfs(path):
            # Only the file of the key is read-only, as with a mount on a part of /proc/sys.
            ro = read_only and path == "/proc/sys/net/ipv4/ip_forward"
            return type("S", (), {"f_flag": os.ST_RDONLY if ro else 0})()

        with patch.object(host, "run", run), \
                patch.object(host.os, "statvfs", statvfs), \
                patch.object(host, "can_admin_network", return_value=net_admin):
            with self.assertRaises(MicroVMError) as caught:
                host.write_sysctl("net.ipv4.ip_forward", "1")
        return str(caught.exception)

    def test_a_read_only_proc_sys_is_named(self):
        message = self._refused(read_only=True, net_admin=True)
        self.assertIn("/proc/sys/net/ipv4/ip_forward is read-only", message)
        self.assertNotIn("CAP_NET_ADMIN", message)

    def test_a_sysctl_that_exits_1_gets_the_same_diagnosis(self):
        message = self._refused(read_only=True, net_admin=True, returncode=1)
        self.assertIn("is read-only", message)

    def test_a_missing_capability_is_named(self):
        self.assertIn("does not have CAP_NET_ADMIN", self._refused(read_only=False, net_admin=False))

    def test_another_refusal_gives_the_output_of_sysctl(self):
        message = self._refused(read_only=False, net_admin=True)
        self.assertIn("permission denied on key", message)
        self.assertNotIn("CAP_NET_ADMIN", message)


class PingCauseTests(unittest.TestCase):
    def _wait(self, ping):
        def run(command, **_):
            return ping(command) if command[0] == "ping" else _result(command)

        with patch.object(network, "run", run), \
                patch.object(network.serial, "detect_initramfs_fatal", return_value=None), \
                patch.object(network.log, "LOGGER"):
            with self.assertRaises(MicroVMError) as caught:
                network.wait_guest_network_ready("[t]", "192.0.2.2", 0.1, None)
        return str(caught.exception)

    def test_a_ping_that_cannot_run_is_named(self):
        message = self._wait(lambda c: _result(c, 2, stderr="ping: socket: Operation not permitted"))
        self.assertIn("ping cannot run on this host", message)
        self.assertIn("Operation not permitted", message)
        self.assertNotIn("Guest network did not become ready", message)

    def test_a_guest_that_does_not_answer_keeps_its_message(self):
        message = self._wait(lambda c: _result(c, 1, stdout="1 packets transmitted, 0 received"))
        self.assertIn("Guest network did not become ready", message)


if __name__ == "__main__":
    unittest.main()
