"""A netfilter rule as data, so both backends can render the same intent.

Only the shapes nodo actually uses are modelled. That is deliberate: a general
rule builder would be far more code and far more ways to be wrong, and every rule
this node writes fits in here.

Every rule carries a **unique** comment, and deletion is by comment. That is what
makes tearing a VM's rules down correct on both backends: ``nft`` deletes by
handle and ``iptables`` by reconstructing the rule from its own ``-S`` output, so
neither has to re-derive the exact arguments a previous version of nodo used.
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Tuple

from src.utils.firewall.errors import RuleError

# nft caps comments at 128 bytes; iptables allows 256. Stay under the smaller one.
MAX_COMMENT_LENGTH = 127


class Chain(Enum):
    """The hooks nodo writes to, plus the one chain it owns off to the side.

    ``FORWARD_COMPAT`` is not a hook. It is ``NODO_FWD``, a regular chain in the
    ``ip filter`` compatibility table that FORWARD jumps to -- the single place
    nodo writes outside its own nft tables, and the reason it is a named chain
    rather than loose rules is that a named chain has an owner and a teardown.
    See ``compat.py``. It exists only under ``IptablesBackend``; asking
    ``NftBackend`` for it is an error, not a silent no-op.

    ``FORWARD_V6`` is the forward hook for IPv6 only. Under ``NftBackend`` it is
    the same ``inet nodo`` forward chain, and the rule gets ``meta nfproto ipv6``.
    Under ``IptablesBackend`` it is the FORWARD chain of ``ip6tables``. A rule
    there must not match an IPv4 address.

    ``SOURCE`` is prerouting, before connection tracking and NAT, for both input
    and forward. It holds the source address check of each guest (#939). Under
    ``IptablesBackend`` it is the PREROUTING chain of the ``raw`` table.
    """

    INPUT = "input"
    FORWARD = "forward"
    PREROUTING = "prerouting"
    POSTROUTING = "postrouting"
    FORWARD_COMPAT = "forward_compat"
    FORWARD_V6 = "forward_v6"
    SOURCE = "source"

    @property
    def is_nat(self) -> bool:
        return self in (Chain.PREROUTING, Chain.POSTROUTING)


class Verdict(Enum):
    ACCEPT = "accept"
    DROP = "drop"
    MASQUERADE = "masquerade"
    DNAT = "dnat"
    JUMP = "jump"


# IFNAMSIZ leaves 15 usable characters.
MAX_INTERFACE_LENGTH = 15
_MAC = re.compile(r"[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}")
_UNSAFE_INTERFACE_CHARS = " \t\n\"';`$|&<>*?!"


def _validate_interface(value: Optional[str], label: str) -> Optional[str]:
    """An interface name, checked here rather than at each call site.

    Every rule goes through this model, so this is the one place that sees them
    all. Kept strict: these are handed to iptables as argv, and a name carrying a
    wildcard would silently widen the match rather than fail.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        raise RuleError(f"{label} is empty.")
    if len(text) > MAX_INTERFACE_LENGTH:
        raise RuleError(
            f"{label} {text!r} is longer than the {MAX_INTERFACE_LENGTH} characters "
            "an interface name can have."
        )
    if any(ch in text for ch in _UNSAFE_INTERFACE_CHARS):
        raise RuleError(f"{label} {text!r} is not a safe interface name.")
    return text


def _validate_port(value: Optional[int], label: str) -> Optional[int]:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise RuleError(f"{label} must be an int, got {value!r}.")
    if not 1 <= value <= 65535:
        raise RuleError(f"{label} {value} is outside 1-65535.")
    return value


@dataclass(frozen=True)
class Rule:
    """One netfilter rule, backend-agnostic.

    ``at_head`` mirrors ``iptables -I``: nodo's egress policy depends on ordering,
    because the per-VM allow rules must sit above the blanket NEW drop that
    ``block_all`` installs. Rules added later with ``at_head`` therefore take
    precedence, exactly as they did with ``-I``.
    """

    chain: Chain
    comment: str
    verdict: Verdict = Verdict.ACCEPT
    source: Optional[str] = None
    source_is_negated: bool = False
    source_mac: Optional[str] = None
    destination: Optional[str] = None
    destination_is_negated: bool = False
    #: The destination is an address of the host, whichever it is.
    destination_is_local: bool = False
    protocol: Optional[str] = None
    dport: Optional[int] = None
    sport: Optional[int] = None
    in_interface: Optional[str] = None
    in_interface_is_negated: bool = False
    out_interface: Optional[str] = None
    out_interface_is_negated: bool = False
    ct_states: Tuple[str, ...] = field(default_factory=tuple)
    dnat_to: Optional[str] = None
    jump_to: Optional[str] = None
    at_head: bool = False

    def __post_init__(self):
        if not self.comment or not self.comment.strip():
            raise RuleError("Every nodo rule must carry a comment; deletion is by comment.")
        if len(self.comment) > MAX_COMMENT_LENGTH:
            raise RuleError(
                f"Comment is {len(self.comment)} bytes, over the {MAX_COMMENT_LENGTH} "
                f"nft allows: {self.comment}"
            )
        if self.protocol is not None and self.protocol not in ("tcp", "udp"):
            raise RuleError(f"Unsupported protocol {self.protocol!r}. Supported: tcp, udp.")
        if (self.dport is not None or self.sport is not None) and not self.protocol:
            raise RuleError("A port match needs a protocol.")
        if self.source_mac is not None and not _MAC.fullmatch(self.source_mac):
            raise RuleError(f"source_mac {self.source_mac!r} is not a MAC address.")
        _validate_port(self.dport, "dport")
        _validate_port(self.sport, "sport")
        if self.verdict is Verdict.DNAT and not self.dnat_to:
            raise RuleError("A DNAT rule needs dnat_to.")
        if self.verdict is not Verdict.DNAT and self.dnat_to:
            raise RuleError("dnat_to only applies to a DNAT rule.")
        if self.verdict is Verdict.MASQUERADE and self.chain is not Chain.POSTROUTING:
            raise RuleError("MASQUERADE only belongs in postrouting.")
        if self.verdict is Verdict.DNAT and self.chain is not Chain.PREROUTING:
            raise RuleError("DNAT only belongs in prerouting.")
        if self.destination_is_negated and not self.destination:
            raise RuleError("A negated destination needs a destination.")
        if self.destination_is_local and self.destination:
            raise RuleError("A rule matches a destination or the local addresses, not both.")
        _validate_interface(self.in_interface, "in_interface")
        _validate_interface(self.out_interface, "out_interface")
        if self.in_interface_is_negated and not self.in_interface:
            raise RuleError("A negated in_interface needs an in_interface.")
        if self.out_interface_is_negated and not self.out_interface:
            raise RuleError("A negated out_interface needs an out_interface.")
        if self.verdict is Verdict.JUMP and not self.jump_to:
            raise RuleError("A JUMP rule needs jump_to.")
        if self.verdict is not Verdict.JUMP and self.jump_to:
            raise RuleError("jump_to only applies to a JUMP rule.")
        if self.chain is Chain.FORWARD_V6 and (self.source or self.destination):
            raise RuleError("An IPv6 forward rule cannot match an IPv4 address.")


def truncate_comment(comment: str) -> str:
    """Keep a comment inside nft's limit without losing its identifying tail.

    The tail is what distinguishes one rule from another (address, port,
    protocol), so an over-long comment loses characters from the middle of the
    VM id rather than from either end.
    """
    if len(comment) <= MAX_COMMENT_LENGTH:
        return comment
    keep = MAX_COMMENT_LENGTH - 3
    head = keep // 2
    tail = keep - head
    return f"{comment[:head]}...{comment[-tail:]}"
