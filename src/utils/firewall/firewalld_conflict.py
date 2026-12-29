"""firewalld and the iptables backend of nodo: no instance starts (#941).

With the ``iptables`` backend, the rules that isolate the guests are in the tables
that firewalld can flush. A reload, a start or a restart of firewalld then removes
them while the guests run. The configuration that decides this (``FirewallBackend``,
the direct rules) is in files that only root can read, so the node does not try to
tell the configurations apart: it starts no instance while firewalld runs.

The nftables backend keeps its rules in tables of its own, which firewalld does not
flush. It is not concerned.
"""
import shutil
from typing import Optional

from src.utils.firewall.backends import IptablesBackend

#: The exit code of ``firewall-cmd --state`` when firewalld does not run.
NOT_RUNNING = 252

FIX = ("To fix it, install nft (the package 'nftables') and restart the node, or stop "
       "firewalld (sudo systemctl disable --now firewalld).")


def _firewalld_state(run) -> Optional[bool]:
    """Whether firewalld runs. None when it cannot be told."""
    if not shutil.which("firewall-cmd"):
        return False
    try:
        proc = run(["firewall-cmd", "--state"])
    except Exception:
        return None
    if proc.returncode == 0:
        return True
    return False if proc.returncode == NOT_RUNNING else None


def refusal(backend, run=None) -> Optional[str]:
    """Why no instance can start with ``backend`` on this host, or None.

    A state of firewalld that cannot be told refuses too: a wrong start leaves a
    guest without isolation, and a wrong refusal only leaves a message.
    """
    if not isinstance(backend, IptablesBackend):
        return None
    if run is None:
        from src.utils.firewall.firewalld_bridge import _default_runner as run
    running = _firewalld_state(run)
    if running is False:
        return None
    state = ("firewalld is running" if running else
             "it cannot tell whether firewalld is running ('firewall-cmd --state' failed)")
    return ("This node does not start instances: its firewall backend is iptables and "
            f"{state}. A reload or restart of firewalld can remove the rules that isolate "
            f"the instances. {FIX}")
