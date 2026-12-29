"""The node starts no instance with the iptables backend and a running firewalld (#941).

No command of the host runs: the backend, ``firewall-cmd`` and the config are fakes.
"""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from src.utils.firewall import firewalld_conflict
from src.utils.firewall.backends import IptablesBackend, NftBackend
from src.virtualizers.microvm import network
from src.virtualizers.microvm.errors import HostFailure


def state(code):
    return lambda command: subprocess.CompletedProcess(command, code, "", "")


def fails(command):
    raise subprocess.TimeoutExpired(command, 10)


class RefusalTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(firewalld_conflict.shutil, "which", return_value="/usr/bin/x")
        self.which = patcher.start()
        self.addCleanup(patcher.stop)
        self.iptables = IptablesBackend(run=state(0))

    def refusal(self, run, backend=None):
        return firewalld_conflict.refusal(backend or self.iptables, run=run)

    def test_running_refuses_and_names_the_fix(self):
        reason = self.refusal(state(0))
        self.assertIn("firewalld is running", reason)
        self.assertIn("install nft", reason)
        self.assertIn("stop firewalld", reason)

    def test_not_running_allows(self):
        self.assertIsNone(self.refusal(state(firewalld_conflict.NOT_RUNNING)))

    def test_a_state_that_cannot_be_told_refuses(self):
        for run in (state(1), state(253), fails):
            self.assertIn("cannot tell", self.refusal(run))

    def test_no_firewalld_allows(self):
        self.which.return_value = None
        self.assertIsNone(self.refusal(fails))

    def test_the_nftables_backend_is_not_concerned(self):
        self.assertIsNone(self.refusal(fails, backend=NftBackend(run=fails)))


class NodeTests(unittest.TestCase):
    """What the node does with the reason."""

    def setUp(self):
        self.config = mock.MagicMock()
        for target, name, value in (
            (network, "can_admin_network", lambda: True),
            (network.vm_firewall, "backend", lambda: None),
            (network, "ConfigManager", lambda: self.config),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def refuse(self, reason):
        return mock.patch.object(network.firewalld_conflict, "refusal", return_value=reason)

    def test_the_notice_follows_the_reason(self):
        with self.refuse("why"):
            self.assertEqual(network.firewalld_refusal(), "why")
        self.config.emit_firewalld_refusal_notice.assert_called_once()
        with self.refuse(None):
            self.assertIsNone(network.firewalld_refusal())
        self.config.clear_firewalld_refusal_notice.assert_called_once()

    def test_the_preflight_of_both_virtualizers_raises_the_nodes_own_failure(self):
        with self.refuse("why"), \
                mock.patch.object(network, "ensure_command_available"), \
                mock.patch.object(network.shutil, "which", return_value="/usr/bin/nft"), \
                mock.patch.object(network, "ensure_guest_bridge") as bridge:
            with self.assertRaisesRegex(HostFailure, "why"):
                network.preflight()
        bridge.assert_not_called()

    def test_a_revive_is_refused_before_the_old_guest_is_stopped(self):
        from src.manager import manager

        with self.refuse("why"), \
                mock.patch.object(manager.sc, "is_local_instance_suspended", return_value=True), \
                mock.patch.object(manager.sc, "get_service_id_by_container_id", return_value="s"), \
                mock.patch.object(manager.sc, "get_internal_father_id", return_value="f"), \
                mock.patch.object(manager.sc, "get_sys_req", return_value={}), \
                mock.patch("src.utils.utils.read_service_outline", return_value=mock.Mock()), \
                mock.patch.object(manager, "kill") as kill, \
                mock.patch.object(manager, "vm_execute") as execute:
            with self.assertRaisesRegex(HostFailure, "why"):
                manager._revive_locked("token")
        kill.assert_not_called()
        execute.assert_not_called()

    def test_a_wake_is_refused_before_any_change(self):
        from src.manager import hibernation

        with self.refuse("why"), \
                mock.patch.object(hibernation.sc, "is_local_instance_hibernated", return_value=True), \
                mock.patch.object(hibernation, "check_shares_for_wake"), \
                mock.patch.object(hibernation, "modify_sysreq") as modify, \
                mock.patch.object(hibernation, "_zero_row") as zero:
            with self.assertRaisesRegex(hibernation.HibernationRefused, "why"):
                hibernation.wake_instance("token", mock.Mock())
        modify.assert_not_called()
        zero.assert_not_called()


class AlertTests(unittest.TestCase):
    def test_nodo_info_shows_the_notice(self):
        from src.utils.config import FIREWALLD_REFUSAL_NOTICE_FILE
        from src.utils.operator_alerts import firewalld_refusal_alert

        with tempfile.TemporaryDirectory() as directory:
            manager = mock.Mock(config_path=os.path.join(directory, "config.yaml"))
            self.assertIsNone(firewalld_refusal_alert(manager))
            with open(os.path.join(directory, FIREWALLD_REFUSAL_NOTICE_FILE), "w") as handle:
                handle.write("the reason")
            alert = firewalld_refusal_alert(manager)
        self.assertEqual(alert.detail, "the reason")
        self.assertIn("stop firewalld", alert.summary)


if __name__ == "__main__":
    unittest.main()
