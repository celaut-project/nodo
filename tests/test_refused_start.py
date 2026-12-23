"""A node that refuses to start ends its process and starts no manager thread (#829).

``_exit`` and ``_serve`` are read out of ``nodo.py``, as
``tests/test_cli_exit_flushes_stdout.py`` does: importing the dispatcher loads the
config and the whole node.
"""
import os
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_IMPORT_ERROR = None
try:
    from src import serve as serve_module
except Exception as import_exc:  # pragma: no cover - environment-dependent
    _IMPORT_ERROR = import_exc
    serve_module = None


def _definition(name: str) -> str:
    """``def name`` in ``nodo.py``, up to the next top-level definition."""
    with open(os.path.join(_ROOT, "nodo.py"), encoding="utf-8") as f:
        source = f.read()
    start = source.index(f"def {name}(")
    return source[start:source.index("\ndef ", start + 1)]


class RefusedStartExitTests(unittest.TestCase):
    def test_a_refusal_ends_the_process_with_a_thread_that_is_not_a_daemon(self):
        script = "\n".join([
            "import os, sys, threading",
            "from src.utils.firewall.gateway import defer_operator_notice",
            _definition("_exit"),
            _definition("_serve"),
            "def serve():",
            "    threading.Thread(target=threading.Event().wait, daemon=False).start()",
            "    print('before the refusal')",
            "    defer_operator_notice('the operator notice')",
            "    raise SystemExit(1)",
            "_serve(serve)",
        ])

        # A process that waits for the thread ends here with TimeoutExpired.
        done = subprocess.run(
            [sys.executable, "-c", script], cwd=_ROOT, capture_output=True,
            text=True, timeout=60,
        )

        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("before the refusal", done.stdout)
        self.assertIn("the operator notice", done.stderr)

    def test_the_serve_command_goes_through_the_helper(self):
        with open(os.path.join(_ROOT, "nodo.py"), encoding="utf-8") as f:
            lines = [line.strip() for line in f]

        self.assertIn("_serve(serve)", lines)
        self.assertEqual(lines.count("serve()"), 1)  # the call inside the helper


@unittest.skipIf(_IMPORT_ERROR is not None, f"src.serve unavailable: {_IMPORT_ERROR}")
class ManagerStartsAfterThePortCheckTests(unittest.TestCase):
    """``serve()`` with each effect on the host replaced."""

    def setUp(self):
        self.order = []
        env = MagicMock()
        env.get_gateway_port.return_value = 50051
        env.get_plaintext_gateway_port.return_value = 0
        for name, value in (
            ("env_manager", env),
            ("_sweep_leaked_probes", MagicMock()),
            ("_ensure_guest_bridge", MagicMock()),
            ("_open_gateway_port", MagicMock()),
            ("_report_network_policy", MagicMock()),
            ("sweep_compat_tables", MagicMock(return_value=0)),
            ("delegated_endpoints", MagicMock()),
            ("hidden_mode", MagicMock(return_value=False)),
            ("Gateway", MagicMock()),
            ("celaut_pb2_grpc", MagicMock()),
            ("grpc", MagicMock()),
            ("server_credentials", MagicMock()),
            ("_start_routing", MagicMock(
                side_effect=lambda port: self.order.append("routing"))),
            ("threading", MagicMock()),
        ):
            patch.object(serve_module, name, value).start()
        serve_module.threading.Thread.side_effect = self._thread
        for target in (
            "src.database.sql_connection.SQLConnection",
            "src.tunneling.inbound.reset",
            "src.gateway.extension_services.add_to_server",
            "src.core_services.benchmark.start_in_background",
        ):
            patch(target).start()
        patch("src.gateway.extension_services.service_names", return_value=()).start()
        self.addCleanup(patch.stopall)

    def _thread(self, *args, **kwargs):
        if kwargs.get("target") is serve_module.manager_thread:
            self.order.append("manager")
        return MagicMock()

    def test_a_refused_port_starts_no_manager_thread(self):
        patch.object(serve_module, "_verify_gateway_ports",
                     side_effect=SystemExit(1)).start()

        with self.assertRaises(SystemExit):
            serve_module.serve()

        self.assertEqual(self.order, [])

    def test_the_manager_thread_starts_after_the_port_check(self):
        patch.object(serve_module, "_verify_gateway_ports",
                     side_effect=lambda *a: self.order.append("verify")).start()

        serve_module.serve()

        self.assertEqual(self.order, ["verify", "routing", "manager"])


if __name__ == "__main__":
    unittest.main()
