"""What rules a guest's network policy consists of, as pure functions.

Separated from the virtualizer adapters on purpose. Deciding *which* rules to
write is the part that enforces isolation -- a mistake here silently opens a
guest's egress -- while resolving a VM's address needs the database and the
config. Keeping the decision pure means it can be tested exhaustively without a
node, which is the only way this code gets real coverage.

Rule ordering matters and is preserved from the iptables implementation this
replaces: ``block_all`` installs a blanket drop of NEW, INVALID and UNTRACKED
packets, and each subsequent allow is inserted *above* it. So an allow added
later wins, exactly as ``iptables -I`` behaved.

Every rule carries a comment that is unique for what it does and prefixed with
the VM it belongs to, so a whole instance's footprint can be torn down with one
prefix instead of replaying the arguments that created it.
"""

import ipaddress
from typing import List, Optional, Tuple

from src.utils.firewall.errors import RuleError
from src.utils.firewall.rules import Chain, Rule, Verdict, truncate_comment

PROTOCOLS: Tuple[str, ...] = ("tcp", "udp")

#: The start of the comment of each rule that nodo writes.
COMMENT_ROOT = "nodo;"
FORWARD_RELATED_ESTABLISHED_COMMENT = "nodo;forward;related_established"
GUEST_IPV6_DROP_COMMENT = "nodo;forward;guest_ipv6_drop"
MASQUERADE_COMMENT_PREFIX = "nodo;masquerade;subnet="
VM_COMMENT_ROOT = "nodo;vm="

COMPAT_COMMENT_PREFIX = "nodo;forward;compat;"
COMPAT_JUMP_COMMENT = f"{COMPAT_COMMENT_PREFIX}jump"


def vm_comment_prefix(vmachine_id: str) -> str:
    """Everything nodo writes for one VM starts with this."""
    identifier = str(vmachine_id).strip()
    if not identifier:
        raise RuleError("A VM rule needs a vmachine_id.")
    return f"{VM_COMMENT_ROOT}{identifier};"


def _comment(vmachine_id: str, suffix: str) -> str:
    return truncate_comment(f"{vm_comment_prefix(vmachine_id)}{suffix}")


def validate_address(value: str, label: str) -> str:
    """A bare address or CIDR, rejected outright if it is neither.

    Replaces the argument-shape regex the iptables path used: these values come
    from config and the database, and a malformed one must never be handed to a
    firewall command.
    """
    text = str(value or "").strip()
    if not text:
        raise RuleError(f"{label} is empty.")
    try:
        if "/" in text:
            ipaddress.ip_network(text, strict=False)
        else:
            ipaddress.ip_address(text)
    except ValueError as e:
        raise RuleError(f"{label} {text!r} is not an address or CIDR: {e}") from e
    return text


def _validate_protocol(protocol: str) -> str:
    text = str(protocol or "").strip().lower()
    if text not in PROTOCOLS:
        raise RuleError(f"Unsupported protocol {protocol!r}. Supported: {', '.join(PROTOCOLS)}.")
    return text


def forward_related_established_rule() -> Rule:
    """The blanket accept for return traffic, which must sit first in the chain."""
    return Rule(
        chain=Chain.FORWARD,
        comment=FORWARD_RELATED_ESTABLISHED_COMMENT,
        verdict=Verdict.ACCEPT,
        ct_states=("RELATED", "ESTABLISHED"),
        at_head=True,
    )


def compat_jump_rule(chain_name: str) -> Rule:
    """The one rule nodo adds to a FORWARD chain it does not own: a jump to its own.

    ``at_head`` is for a FORWARD chain that holds no drop of nodo's. ``compat``
    appends the jump when nodo's drops are in that chain: the jump must be below them.
    """
    return Rule(
        chain=Chain.FORWARD,
        comment=COMPAT_JUMP_COMMENT,
        verdict=Verdict.JUMP,
        jump_to=str(chain_name),
        at_head=True,
    )


def compat_rules(bridge: str) -> List[Rule]:
    """The four guest paths that a foreign FORWARD policy would otherwise swallow.

    They live in nodo's own chain in the compatibility table (``NODO_FWD``), which
    is reached by ``compat_jump_rule``. Each one names a single path, rather than
    one blanket accept for the bridge: an operator reading ``iptables -S NODO_FWD``
    should be able to see exactly what nodo asked for and nothing more.

    * ``guests``    -- parent to child, the path that is routed through the host on
      purpose so nodo's policy can see it (``_ensure_guest_l2_isolation``).
    * ``egress``    -- a guest reaching off this box. Whether it is *allowed* is
      decided in ``inet nodo``, whose drop is terminal; this only keeps someone
      else's policy from deciding it first.
    * ``replies``   -- return traffic for a connection a guest opened. Deliberately
      conntrack-bound rather than a bare ``-o <bridge>``: unsolicited inbound to a
      guest is not a path nodo needs, so it is not one it asks for.
    * ``published`` -- inbound to a published port, which arrives DNAT'd from
      ``ip nodo`` prerouting and is therefore NEW on the forward hook. Matched on
      the DNAT state so it stays as narrow as the reply rule.

    None of this weakens isolation: each drop of nodo's applies before these
    accepts. See ``compat`` for how the position of the jump makes that true.
    """
    name = str(bridge or "").strip()
    if not name:
        raise RuleError("The compatibility rules need a bridge name.")

    def rule(suffix: str, **kwargs) -> Rule:
        return Rule(chain=Chain.FORWARD_COMPAT, comment=f"{COMPAT_COMMENT_PREFIX}{suffix}", **kwargs)

    return [
        rule("guests", in_interface=name, out_interface=name),
        rule("egress", in_interface=name, out_interface=name, out_interface_is_negated=True),
        rule("replies", out_interface=name, ct_states=("RELATED", "ESTABLISHED")),
        rule("published", out_interface=name, ct_states=("DNAT",)),
    ]


def block_all_rules(vmachine_id: str, vm_ip: str) -> List[Rule]:
    """Drop every NEW, INVALID and UNTRACKED packet of a guest.

    This is the default that a guest opts out of with an allow rule.

    One rule with no protocol, so it drops ICMP and every other IP protocol too.
    It used to be one rule for TCP and one for UDP, and everything else went
    through: a guest with no allow at all could ping a server it controls and
    reach it from the host's own address, through the masquerade. On a hidden
    node that is the node's address. ICMP errors for an allowed flow are RELATED,
    so the global accept still lets them through.

    INVALID and UNTRACKED are dropped too (#555). Conntrack marks a TCP RST,
    a SYN+FIN, or an echo reply that nobody asked for as INVALID. Such a packet
    is not NEW and has no conntrack entry, so the masquerade does not change it.
    Without this rule, it left with the own address of the guest, outside Tor.
    """
    source = validate_address(vm_ip, "VM address")
    return [
        Rule(
            chain=Chain.FORWARD,
            comment=_comment(vmachine_id, "block_all"),
            verdict=Verdict.DROP,
            source=source,
            ct_states=("NEW", "INVALID", "UNTRACKED"),
            at_head=True,
        )
    ]


def source_check_rule(vmachine_id: str, vm_ip: str, mac: str, bridge: str) -> Rule:
    """Drop each IPv4 packet that has the MAC of a guest and not its address (#939).

    Every other rule of a guest matches its address, so a guest that uses a
    different one is outside all of them. The MAC identifies the guest here because
    its bridge port is locked to that MAC (``microvm.network.create_tap``).
    """
    name = str(bridge or "").strip()
    if not name:
        raise RuleError("The source check needs a bridge name.")
    source = validate_address(vm_ip, "VM address")
    return Rule(
        chain=Chain.SOURCE,
        comment=_comment(vmachine_id, f"source;{source}"),
        verdict=Verdict.DROP,
        in_interface=name,
        source_mac=mac,
        source=source,
        source_is_negated=True,
    )


def tap_drop_rule(vmachine_id: str, tap: str) -> Rule:
    """Drop each packet that the host reads on the tap itself, not on the bridge (#939).

    A bridge gives the frames to a link-local group address (01:80:c2:00:00:0X) to
    the host on the port, before the port lock and with any source MAC. No rule for
    the bridge matches them. The host reads all other frames of a guest on the
    bridge, so this rule takes nothing that a guest needs.
    """
    name = str(tap or "").strip()
    if not name:
        raise RuleError("The tap drop needs a tap name.")
    return Rule(
        chain=Chain.SOURCE,
        comment=_comment(vmachine_id, f"tap;{name}"),
        verdict=Verdict.DROP,
        in_interface=name,
    )


def guest_ipv6_drop_rule(bridge: str) -> Rule:
    """Drop all IPv6 that a guest sends through the host.

    nodo gives a guest IPv4 only, and every per-VM rule matches an IPv4 address.
    But a guest can set an IPv6 address itself and use the link-local address of
    the bridge as its router. Without this rule, only the host's
    ``net.ipv6.conf.all.forwarding`` decides whether that packet leaves -- with
    no Tor redirect, no masquerade and no ``block_all``. Global, like the
    masquerade, so it is never part of a VM teardown.
    """
    name = str(bridge or "").strip()
    if not name:
        raise RuleError("The guest IPv6 drop needs a bridge name.")
    return Rule(
        chain=Chain.FORWARD_V6,
        comment=GUEST_IPV6_DROP_COMMENT,
        verdict=Verdict.DROP,
        in_interface=name,
        at_head=True,
    )


def allow_connection_rule(
    vmachine_id: str,
    vm_ip: str,
    ip: str,
    port: Optional[int] = None,
    protocol: str = "tcp",
) -> Rule:
    """Let one guest reach one destination, above the blanket drop."""
    source = validate_address(vm_ip, "VM address")
    destination = validate_address(ip, "Destination address")
    resolved = _validate_protocol(protocol)
    target = f"{destination}:{port}" if port is not None else destination
    return Rule(
        chain=Chain.FORWARD,
        comment=_comment(vmachine_id, f"allow;{target}/{resolved}"),
        verdict=Verdict.ACCEPT,
        source=source,
        destination=destination,
        protocol=resolved,
        dport=port,
        at_head=True,
    )


def allow_host_connection_rule(
    vmachine_id: str,
    vm_ip: str,
    host_ip: str,
    port: Optional[int] = None,
    protocol: str = "tcp",
) -> Rule:
    """Let one guest reach a service on the host itself.

    Separate from ``allow_connection_rule`` because of the chain, and the chain is
    the whole point. A packet addressed to one of the host's own addresses -- the
    guest bridge's gateway IP is one -- is delivered locally, so it is evaluated on
    the *input* hook and never reaches forward. The same allow written in FORWARD,
    which is what nodo wrote for the node's own gateway port and for the guest
    resolver, cannot match a single packet: it sits in the ruleset (and is
    announced in the log) as though it granted an access it plays no part in.

    There is deliberately no input-side counterpart to ``block_all``: the node's
    gateway has to stay reachable for every guest that runs on it, and the accept
    that opens that port (``firewall.gateway.ensure_gateway_port_open``) is
    source-agnostic on purpose, because peers reach the same port from off-host.
    So this rule states a guest's intended access to the host rather than gating
    it -- but stated on the hook where it can be true.
    """
    source = validate_address(vm_ip, "VM address")
    destination = validate_address(host_ip, "Host address")
    resolved = _validate_protocol(protocol)
    target = f"{destination}:{port}" if port is not None else destination
    return Rule(
        chain=Chain.INPUT,
        comment=_comment(vmachine_id, f"allow_host;{target}/{resolved}"),
        verdict=Verdict.ACCEPT,
        source=source,
        destination=destination,
        protocol=resolved,
        dport=port,
        at_head=True,
    )


def allow_all_egress_rule(vmachine_id: str, vm_ip: str) -> Rule:
    """Unrestricted egress, for a service whose network tag is '*'."""
    return Rule(
        chain=Chain.FORWARD,
        comment=_comment(vmachine_id, "allow_all_egress"),
        verdict=Verdict.ACCEPT,
        source=validate_address(vm_ip, "VM address"),
        at_head=True,
    )


def tor_redirect_rules(
    vmachine_id: str,
    vm_ip: str,
    tor_ip: str,
    tor_port: int,
    ip: Optional[str] = None,
    port: Optional[int] = None,
    except_subnet: Optional[str] = None,
) -> List[Rule]:
    """Send a guest's TCP to one destination (or to all, without ``ip``) into Tor.

    For a hidden node (``routing.HIDDEN``): the connection is translated to Tor's
    ``TransPort`` on the host, which reads the original destination and opens it from a
    Tor exit. Nothing is accepted in FORWARD, so ``block_all`` still drops whatever this
    does not translate -- UDP and ICMP among it.

    ``except_subnet`` leaves a destination range alone (the guest subnet, for ``*``),
    so the guest still reaches the gateway and the instances that run on this node.
    """
    source = validate_address(vm_ip, "VM address")
    tor = validate_address(tor_ip, "Tor address")
    if ip is not None and except_subnet is not None:
        raise RuleError("A redirect has either one destination or an excepted range.")
    destination = validate_address(ip, "Destination address") if ip is not None else None
    excepted = validate_address(except_subnet, "Excepted subnet") if except_subnet else None
    if destination is not None:
        target = f"{destination}:{port}" if port is not None else destination
    else:
        target = f"all-but-{excepted}" if excepted else "all"
    return [
        Rule(
            chain=Chain.PREROUTING,
            comment=_comment(vmachine_id, f"tor;{target}/tcp"),
            verdict=Verdict.DNAT,
            source=source,
            destination=destination or excepted,
            destination_is_negated=bool(excepted),
            protocol="tcp",
            dport=port,
            dnat_to=f"{tor}:{int(tor_port)}",
        ),
        allow_host_connection_rule(vmachine_id, vm_ip, tor, int(tor_port), "tcp"),
    ]


def tor_dns_redirect_rules(vmachine_id: str, vm_ip: str, dns_ip: str, dns_port: int) -> List[Rule]:
    """Send a guest's DNS over UDP into Tor's ``DNSPort``, whatever resolver it names.

    For a hidden node with a ``*`` service. nodo gives the guest no resolver, so the
    guest uses its own -- usually over UDP 53, which ``block_all`` drops. Translated
    here, the query is answered by a Tor exit instead, and no resolver sees the node.
    DNS over TCP already goes through the ``TransPort`` (``tor_redirect_rules``).
    """
    source = validate_address(vm_ip, "VM address")
    dns = validate_address(dns_ip, "Tor DNS address")
    return [
        Rule(
            chain=Chain.PREROUTING,
            comment=_comment(vmachine_id, "tor_dns;53/udp"),
            verdict=Verdict.DNAT,
            source=source,
            protocol="udp",
            dport=53,
            dnat_to=f"{dns}:{int(dns_port)}",
        ),
        allow_host_connection_rule(vmachine_id, vm_ip, dns, int(dns_port), "udp"),
    ]


def masquerade_rule(subnet: str) -> Rule:
    """Source-NAT the guest subnet on its way off this host.

    Global rather than per-VM: removing it while another instance is running
    would cut that instance's connectivity, so it is never part of a VM teardown.
    """
    network = validate_address(subnet, "Guest subnet")
    if "/" not in network:
        raise RuleError(f"Guest subnet {network!r} must be a CIDR.")
    return Rule(
        chain=Chain.POSTROUTING,
        comment=f"{MASQUERADE_COMMENT_PREFIX}{network}",
        verdict=Verdict.MASQUERADE,
        source=network,
        destination=network,
        destination_is_negated=True,
    )


def port_forward_rules(
    vmachine_id: str,
    vm_ip: str,
    protocol: str,
    external_port: int,
    internal_port: int,
    bridge: str,
) -> List[Rule]:
    """Publish a guest port on the host: the DNAT plus the two it needs to work.

    PREROUTING is where the translation happens; the FORWARD pair is what lets
    the translated packet and its replies through the guest policy. OUTPUT is
    deliberately not involved -- it only sees traffic the host itself originates.

    The DNAT takes only a packet that is addressed to the host. Without that match
    it also takes the traffic of each guest to that port on a different machine (#940).

    The inbound accept goes to the head: a foreign ``REJECT`` in FORWARD must not
    come before it. There it is above the drop of each older guest, so it takes no
    packet that comes from ``bridge``: a guest could use it to pass its block. It
    takes only a translated (DNAT) connection.
    """
    destination = validate_address(vm_ip, "VM address")
    resolved = _validate_protocol(protocol)
    external = int(external_port)
    internal = int(internal_port)
    name = str(bridge or "").strip()
    if not name:
        raise RuleError("A published port needs the name of the guest bridge.")

    return [
        Rule(
            chain=Chain.PREROUTING,
            comment=_comment(vmachine_id, f"dnat;{resolved};{external}"),
            verdict=Verdict.DNAT,
            protocol=resolved,
            destination_is_local=True,
            dport=external,
            dnat_to=f"{destination}:{internal}",
        ),
        Rule(
            chain=Chain.FORWARD,
            comment=_comment(vmachine_id, f"dnat_in;{resolved};{internal}"),
            verdict=Verdict.ACCEPT,
            destination=destination,
            protocol=resolved,
            dport=internal,
            in_interface=name,
            in_interface_is_negated=True,
            ct_states=("DNAT",),
            at_head=True,
        ),
        Rule(
            chain=Chain.FORWARD,
            comment=_comment(vmachine_id, f"dnat_out;{resolved};{internal}"),
            verdict=Verdict.ACCEPT,
            source=destination,
            protocol=resolved,
            sport=internal,
            ct_states=("ESTABLISHED", "RELATED"),
        ),
    ]
