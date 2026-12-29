import sys
import threading
from concurrent import futures

import grpc

from protos import celaut_pb2, celaut_pb2_grpc
from src.gateway.gateway import Gateway
from src.routing.policy import announce_onion, hidden_mode
from src.gateway.utils import plaintext_gateway_host
from src.manager.maintain import manager_thread
from src.tunneling import delegated_endpoints
from src.utils import logger as log
from src.utils.config import ConfigManager
from src.utils.firewall.gateway import (
    GatewayPortUnavailable,
    defer_operator_notice,
    ensure_gateway_port_open,
    operator_notice,
)
from src.utils.firewall.legacy import sweep_compat_tables
from src.utils.firewall.reachability import (
    ProbeResult,
    probe_tcp_from_bridge,
    sweep_leaked_probes,
)
from src.identity.grpc_transport import NO_COMPRESSION_OPTIONS, server_credentials
from src.utils.network_policy import NetworkPolicy, NetworkPolicyConfigError

env_manager = ConfigManager()


def _gateway_port_call(port: int, *, verify: bool) -> ProbeResult:
    """Apply nodo's accept rule for ``port``, optionally probing it afterwards."""
    return ensure_gateway_port_open(
        port=port,
        bridge=str(env_manager.get("virtualizers.ch.NETWORK_BRIDGE_NAME", "nodo-br-ch")),
        gateway_ip=str(env_manager.get("virtualizers.ch.NETWORK_GATEWAY_IP", "192.168.200.1")),
        subnet=str(env_manager.get("virtualizers.ch.NETWORK_SUBNET", "192.168.200.0/24")),
        verify=verify,
        strict=True,
        config_path=env_manager.config_path,
        log=log.LOGGER,
    )


def _sweep_leaked_probes() -> None:
    """Delete the probe namespaces a previous daemon left on the guest bridge.

    A daemon killed mid-probe never runs the probe's cleanup, and the namespace it
    leaves keeps an address on the bridge that a guest can be given (#493). The
    allocator skips those addresses, but only a sweep gives them back.
    """
    try:
        removed = sweep_leaked_probes()
        if removed:
            log.LOGGER(
                f"Removed {len(removed)} leaked reachability-probe namespace(s) and "
                f"link(s): {', '.join(removed)}"
            )
    except Exception as e:
        log.LOGGER(f"Could not sweep leaked reachability-probe namespaces: {e}")


def _live_instance_ids():
    """The ids of the instances that this node has, or None if it cannot read them."""
    try:
        from src.database.sql_connection import SQLConnection
        from src.virtualizers.microvm.runtime_state import list_runtime_states

        return set(SQLConnection().get_all_internal_containers_ids()) | set(list_runtime_states())
    except Exception as e:
        log.LOGGER(f"Could not read the instances of this node: {e}")
        return None


def _ensure_guest_bridge() -> None:
    """Bring up the guest bridge now, rather than on the first instance launch.

    The bridge is the only place the gateway port can be probed from the way a
    guest reaches it, so creating it here is what makes the verification below
    conclusive on a node that has never run anything. Without it the probe can only
    answer "the bridge does not exist yet", which is how this node ran for two days
    with a gateway port firewalld was rejecting: the check existed, it just had
    nowhere to run from.

    Best-effort: a host where the bridge cannot be created cannot launch instances
    either, and that failure belongs to the launch path with its own diagnostics.
    Here it only costs an inconclusive probe, which is reported as such.
    """
    try:
        from src.virtualizers.microvm.network import ensure_guest_bridge

        ensure_guest_bridge()
    except Exception as e:
        log.LOGGER(
            f"Could not bring up the guest bridge before verifying the gateway port: {e}. "
            "The port cannot be proven reachable until an instance has run."
        )
    # firewalld's verdict on the bridge, read now rather than at the first launch:
    # the daemon is the one process with root, and what it stores here is what
    # 'nodo info' / 'nodo status' show an operator who has none (#624).
    try:
        from src.virtualizers.microvm.network import _report_firewalld_zone

        _report_firewalld_zone()
    except Exception as e:
        log.LOGGER(f"Could not read firewalld's verdict on the guest bridge: {e}")
    try:
        from src.virtualizers.microvm.network import firewalld_refusal

        firewalld_refusal()
    except Exception as e:
        log.LOGGER(f"Could not tell whether firewalld stops the starts of instances: {e}")


def _open_gateway_port(port: int) -> None:
    """Re-open the gateway port in the host firewall, before anything binds it.

    Netfilter rules do not survive a reboot but config.yaml does, so the accept
    rule has to be re-applied on every start rather than only when the port is
    first assigned -- otherwise the first reboot silently closes the gateway for
    good.

    No probe here: nothing is listening yet, and a connect to a port with no
    listener fails whatever the firewall says (see
    ``src.utils.firewall.reachability``). Verification happens in
    ``_verify_gateway_port``, once the server is up and can answer.
    """
    try:
        _gateway_port_call(port, verify=False)
    except GatewayPortUnavailable as e:
        _refuse_to_start(e)


def _verify_gateway_port(port: int) -> None:
    """Check a guest can actually reach the gateway, now that it is listening.

    The probe is what turns a silent misconfiguration into a startup failure. This
    node ran for two days with a correct accept rule that a higher-priority
    foreign chain was rejecting: every service it accepted was unable to call back
    into the gateway, and nothing noticed, because nothing ever tried the path a
    guest takes. An unreachable gateway is worse than a stopped node, so a
    conclusive failure stops here.

    It has to run *after* ``server.start()``: the answer is only conclusive when
    something is there to answer.
    """
    if not bool(env_manager.get("network.VERIFY_GATEWAY_REACHABILITY", True)):
        return
    if env_manager.gateway_port_passed(port):
        log.LOGGER(
            f"Gateway port {port} was already proven reachable in this boot; skipping "
            "the probe."
        )
        return
    try:
        probe = _gateway_port_call(port, verify=True)
    except GatewayPortUnavailable as e:
        _refuse_to_start(e)
        return

    # Only a conclusive yes is recorded, and an inconclusive probe does not raise --
    # so "it did not fail" is not the test. A marker written on an unknown would be
    # the original bug in a new place: a port nobody proved, never checked again.
    if probe.reachable is True:
        env_manager.mark_gateway_port_passed(port)


def _verify_plaintext_gateway_port(port: int) -> None:
    """The plaintext port's counterpart of ``_verify_gateway_port`` -- never fatal.

    Guests are the only intended audience: the TLS port is what peers and the CLI
    dial, and ``network.GATEWAY_PLAINTEXT_PORT`` is not announced to either (issue
    #257 / ``docs/FIREWALL.md``). So a failure here means every service this node
    launches from now on is handed an address in its ``__config__.gateway`` that it
    cannot call back into -- resource changes, dependency launches and observation
    all go quiet -- which is worth an operator alert, but never worth refusing to
    serve: peers keep working through the TLS port regardless.

    Reuses the exact probe the TLS port uses (``probe_tcp_from_bridge``, guest
    subnet, real packet, not a read of the ruleset) because the failure mode is the
    same one: an accept rule can exist and still lose to a foreign chain on the
    same input hook. It does not, unlike the TLS path, open or withdraw any accept
    rule of its own -- the plaintext port gets no *global* rule (only the per-VM
    ones the launch path writes for the guest it hands this port to), so there is
    nothing here for nodo to open or take back.
    """
    if not port:
        return
    if not bool(env_manager.get("network.VERIFY_GATEWAY_REACHABILITY", True)):
        return
    if env_manager.plaintext_gateway_port_passed(port):
        log.LOGGER(
            f"Plaintext gateway port {port} was already proven reachable in this "
            "boot; skipping the probe."
        )
        return

    bridge = str(env_manager.get("virtualizers.ch.NETWORK_BRIDGE_NAME", "nodo-br-ch"))
    gateway_ip = str(env_manager.get("virtualizers.ch.NETWORK_GATEWAY_IP", "192.168.200.1"))
    subnet = str(env_manager.get("virtualizers.ch.NETWORK_SUBNET", "192.168.200.0/24"))
    probe = probe_tcp_from_bridge(bridge=bridge, target_ip=gateway_ip, port=port, subnet=subnet)

    if probe.reachable is True:
        env_manager.mark_plaintext_gateway_port_passed(port)
        log.LOGGER(
            f"Verified plaintext gateway port {port} is reachable from {bridge}: "
            f"{probe.detail}"
        )
        return

    if probe.reachable is None:
        log.LOGGER(
            f"Could not verify the plaintext gateway port {port} from the guest "
            f"subnet ({probe.detail}). Run 'nodo doctor' once an instance has run."
        )
        return

    lines = [
        f"The plaintext gateway port {port} is not reachable from the guest subnet "
        f"{subnet}: {probe.detail} Every service this node launches from now on is "
        "handed this address and will be unable to call back into it.",
    ]
    try:
        from src.utils.firewall.backends import detect_backend

        rejectors = detect_backend().foreign_input_rejectors()
        lines.extend(rejectors.describe())
    except Exception:
        pass
    lines.append("")
    from src.utils.firewall.frontend import detect_scoped_frontend, open_scoped_port_advice

    # Detected once, up front, so both the prose below and the bare command
    # (for `nodo info` and the TUI to show in place) come from the same result,
    # rather than shelling out to the detectors a second time for it.
    frontend = detect_scoped_frontend(port, subnet)
    lines.extend(open_scoped_port_advice(port, subnet=subnet, bridge=bridge, frontend=frontend))
    lines.append("")
    lines.append(
        "Keep the rule scoped to that subnet: this port speaks plain gRPC with no "
        "authentication, and opening it beyond the guests it is handed to would "
        "hand every one of them, and anything else on this LAN, an unauthenticated "
        "path into the node."
    )

    # emit_plaintext_gateway_notice owns the framing, the log line and the disk
    # write; logging the same block here too would put two copies of one alert in
    # app.log, which is the exact noise the framed-notice convention exists to cut.
    env_manager.emit_plaintext_gateway_notice(
        "plaintext gateway unreachable",
        "\n".join(lines),
        command=frontend.command if frontend else None,
        port=port,
    )


def _verify_gateway_ports(server, port: int, plaintext_port: int) -> None:
    """Probe both gateway ports from the guest subnet, once ``server`` is listening.

    An unreachable TLS port stops the node; an unreachable plaintext port never does.
    Both are probed either way, so a refusal over the TLS port still leaves the
    plaintext port's verdict (and its alert in `nodo info` / the TUI) behind.
    """
    try:
        _verify_gateway_port(port)
    except SystemExit:
        # Probe the plaintext port before going down, while its listener is still up:
        # the firewall that just blocked the TLS port almost always blocks this one
        # too, and without this its alert never reaches `nodo info` or the TUI -- the
        # operator opens the TLS port, restarts, and only then learns about the second.
        # Never allowed to replace the refusal it runs inside of.
        try:
            _verify_plaintext_gateway_port(plaintext_port)
        except Exception as e:
            log.LOGGER(f'Could not probe the plaintext gateway port {plaintext_port}: {e}')
        server.stop(0)
        raise

    # Never inside the try above: an unreachable plaintext port is an operator
    # alert, not a reason to stop what the TLS check just proved works.
    _verify_plaintext_gateway_port(plaintext_port)


def _refuse_to_start(e: GatewayPortUnavailable) -> None:
    # Framed like every other gateway-port message, so it stays readable when it
    # lands between whatever else the start path is printing.
    notice = operator_notice("refusing to start", str(e))
    log.LOGGER(notice)
    # Only the "the firewall rejects this port" refusal is persisted: it is the
    # one diagnosis `nodo serve` cannot retry on its own, so it is the one an
    # operator who is not watching this run still needs `nodo info` to surface
    # afterwards. Without this, `nodo info` cannot tell "the firewall is blocking
    # this" from "nobody has started it yet" and keeps sending the operator back
    # to the very command that just failed.
    if e.blocked_by_firewall:
        # emit_gateway_notice defers this same body itself (as well as persisting
        # it to disk for `nodo info`), so deferring `notice` too would print the
        # identical framed block twice at exit.
        env_manager.emit_gateway_notice(e.summary, str(e), command=e.command)
    else:
        # Deferred rather than printed: everything this start path has already
        # written is above it, and in a terminal the last line is the one that
        # gets read. `nodo serve` writes it when it catches the SystemExit below.
        defer_operator_notice(notice)
    raise SystemExit(1) from e


def _report_network_policy() -> None:
    """Print which communication domains this node will serve, once, at start.

    Read here so a policy the node cannot parse stops it now instead of failing
    every launch later, and printed even when it restricts nothing: a control the
    operator cannot see in the log is one they cannot tell is in force (#280).
    """
    try:
        log.LOGGER(f"Network policy -- {NetworkPolicy.from_config().describe()}")
        if hidden_mode():
            from src.routing.policy import service_egress_via_tor
            log.LOGGER(
                "Network policy -- hidden mode: the services' outside TCP goes through Tor; "
                "their UDP to the outside is dropped."
                if service_egress_via_tor() else
                "Network policy -- hidden mode: services that reach '*', a pow: network, "
                "a host name or a seeded tag are not run on this node (a peer may run them)."
            )
    except NetworkPolicyConfigError as e:
        notice = operator_notice("refusing to start", str(e))
        log.LOGGER(notice)
        print(notice, file=sys.stderr, flush=True)
        raise SystemExit(1) from e


def _start_onion_server(virtual_port: int):
    """Serve the gateway to Tor, if this node announces an onion address.

    A second gRPC server on a free loopback port. Tor hosts the onion service and
    forwards to it. The server tells its callers apart from local instances (see
    ``src.gateway.onion_server``). Returns the server, or None.
    """
    if not announce_onion():
        return None
    try:
        from src.gateway.onion_server import OnionOriginInterceptor, bind_onion_server
        from src.gateway.store_full import DescriptorStoreFullInterceptor
        from src.identity.node_identity import get_identity_mnemonic
        from src.routing import registry
        from src.utils.network import get_free_port

        mnemonic = get_identity_mnemonic()
        if not mnemonic:
            raise RuntimeError('this node has no identity.MNEMONIC')
        local_port = get_free_port()
        onion_server = grpc.server(
            futures.ThreadPoolExecutor(max_workers=10),
            interceptors=[OnionOriginInterceptor(), DescriptorStoreFullInterceptor()],
            options=NO_COMPRESSION_OPTIONS,
        )
        celaut_pb2_grpc.add_GatewayServicer_to_server(Gateway(), server=onion_server)
        from src.gateway import extension_services
        extension_services.add_to_server(onion_server)
        if not bind_onion_server(onion_server, local_port):
            raise RuntimeError(f'could not bind 127.0.0.1:{local_port}')
        onion_server.start()
        host = registry.TOR.configure_onion(mnemonic, local_port, virtual_port)
        log.LOGGER(
            f'Onion service: {host}:{virtual_port} -> 127.0.0.1:{local_port}. '
            'It is announced once Tor is up.'
        )
        return onion_server
    except Exception as e:
        log.LOGGER(f'Could not set up the onion service: {e}')
        if hidden_mode():
            # Nothing else makes this node reachable, and falling back to an IP would
            # be the opposite of what was asked.
            raise SystemExit(1) from e
        return None


def _start_routing(virtual_port: int):
    """The onion service, then the routing backends (Tor). Returns the onion server.

    In this order: Tor reads the onion service from the backend when it writes its
    torrc, on the backend's own thread. Started first, an installed Tor gets a torrc
    without ``HiddenServiceDir``, and the node announces an onion address it does not
    host.

    The backends start in the background: Tor takes a while to bootstrap, and with
    routing.tor.ENABLED true on a node that does not have it yet this is also where it
    is installed. Until a backend is ready its addresses are unreachable.
    """
    onion_server = _start_onion_server(virtual_port)
    try:
        from src.routing import registry as routing
        routing.start_backends()
    except Exception as e:
        log.LOGGER(f'Could not start the routing backends: {e}')
    return onion_server


def serve():
    # Resolved before anything else: a node whose gateway port is unassigned or
    # unreachable cannot serve a single request, and every service it accepted
    # would be unable to call back into it.
    #
    # Asked for explicitly. Assignment writes a firewall rule and a config value,
    # so it happens where that is the intent -- here and the installer -- rather
    # than as a side effect of loading the config, which any privileged `nodo`
    # command used to trigger.
    try:
        env_manager.assign_gateway_port_if_unset()
    except GatewayPortUnavailable as e:
        _refuse_to_start(e)
    port = env_manager.get_gateway_port()
    _sweep_leaked_probes()
    _ensure_guest_bridge()
    if not hidden_mode():
        # A hidden node opens nothing: its TLS port listens on loopback, and the only way
        # in from outside is the onion service.
        _open_gateway_port(port)

    _report_network_policy()

    # One-time migration: versions before nodo managed nftables natively wrote
    # their rules through the iptables compatibility tables. On an nftables host
    # those are now duplicates at best, and a stale DNAT pointing a published
    # port at a dead VM at worst.
    try:
        swept = sweep_compat_tables(live_ids=_live_instance_ids(), log=log.LOGGER)
        if swept:
            log.LOGGER(f"Removed {swept} firewall rule(s) left by a pre-nftables nodo.")
    except Exception as e:
        log.LOGGER(f"Could not sweep pre-nftables firewall rules: {e}")

    # Re-open the local tunnel endpoints that delegated instances were given
    # before the last shutdown; clients hold those addresses and cannot be told
    # about new ones.
    try:
        delegated_endpoints.restore()
    except Exception as e:
        log.LOGGER(f'Could not restore delegated tunnel endpoints: {e}')

    # A start that ran when the last daemon stopped did not finish. A request that asks
    # for it again by its reference learns that it failed (#578).
    try:
        from src.database.sql_connection import SQLConnection
        SQLConnection().fail_running_start_refs()
    except Exception as e:
        log.LOGGER(f'Could not close the starts of the last daemon: {e}')

    # Detached `nodo tunnel`s that were running before the restart come back, on the
    # ports their clients were given. In the background: each waits for its child to
    # bind, and the gateway must not wait for that.
    def _restore_detached_tunnels():
        try:
            from src.commands.tunnel import restore_detached
            restore_detached()
        except Exception as e:
            log.LOGGER(f'Could not restore detached tunnels: {e}')

    threading.Thread(
        target=_restore_detached_tunnels, name='restore-detached-tunnels', daemon=True,
    ).start()

    # The inbound-tunnel snapshot on disk is the last daemon's; none of its streams
    # survived it.
    try:
        from src.tunneling import inbound as inbound_tunnels
        inbound_tunnels.reset()
    except Exception as e:
        log.LOGGER(f'Could not reset the inbound tunnel snapshot: {e}')

    # The files of the descriptor store of the form before #803: no code reads them. The
    # rows of that form are removed when the database opens (migrate.py).
    try:
        from src.utils import descriptor_store
        removed = descriptor_store.remove_old_files()
        if removed:
            log.LOGGER(f'Removed {removed} descriptor file(s) of an old form.')
    except Exception as e:
        log.LOGGER(f'Could not remove the descriptor files of an old form: {e}')

    # The index of the texts of the contract, in the background. With it this node tells a
    # sender to skip the texts that it already has, so a peer sends a Peer or a service with
    # none of their bytes (src/utils/descriptor_block_index.py). nodo.py sets it in bee-rpc.
    def _index_contract_blocks():
        try:
            from src.utils import descriptor_block_index, partial_service
            log.LOGGER(f'Indexed {descriptor_block_index.build()} texts of the contract '
                       'and of the descriptor store.')
            partial_service.check_blocks()
        except Exception as e:
            log.LOGGER(f'Could not index the blocks: {e}')

    threading.Thread(
        target=_index_contract_blocks, name='index-contract-blocks', daemon=True,
    ).start()

    # create a gRPC server
    from src.gateway.store_full import DescriptorStoreFullInterceptor
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=30),
                         interceptors=[DescriptorStoreFullInterceptor()],
                         options=NO_COMPRESSION_OPTIONS)
    celaut_pb2_grpc.add_GatewayServicer_to_server(
        Gateway(), server=server
    )
    # Chat and Observe are the services of their extensions, not RPCs of the Gateway.
    from src.gateway import extension_services
    extension_services.add_to_server(server)

    SERVICE_NAMES = (
        celaut_pb2.DESCRIPTOR.services_by_name['Gateway'].full_name,
    ) + extension_services.service_names()

    # The peer- and CLI-facing port is TLS (issue #257): its certificate proves this
    # node's identity key, so a caller can tell it reached us and not whoever holds the
    # address now. This is the only port announced to peers, and the only one this
    # node's own client code ever dials.
    if hidden_mode():
        server.add_secure_port('127.0.0.1:' + str(port), server_credentials())
        log.LOGGER(f'Hidden mode: the gateway listens on 127.0.0.1:{port} only.')
    else:
        server.add_secure_port('[::]:' + str(port), server_credentials())

    # ...and, optionally, the same servicer in plain gRPC on a second port, for the
    # services this node runs -- they speak plain gRPC and are handed this port in
    # their `__config__.gateway` -- and for external callers that do not want TLS.
    # One `Gateway()` on two ports rather than a second server: same handlers, same
    # threads, no duplicated path to keep in step. TLS is what we *offer*; requiring
    # it of a service we execute would mean shipping certificate pinning into every
    # service SDK for a hop that never leaves the host.
    #
    # It binds one address, never `[::]`: the very address the config file already
    # names as this node's gateway -- `virtualizers.ch.NETWORK_BRIDGE_NAME`, resolved
    # through the same `peer_gateway_instance` path that writes `__config__.gateway`.
    # That is the proto contract talking, so the port answers exactly where a service
    # was told to find it and nowhere else. Binding every interface would put the whole
    # unauthenticated Gateway API on any network this host can be reached from, which
    # the TLS port exists precisely to prevent; loopback is the fallback when the bridge
    # is not up yet.
    plaintext_port = env_manager.get_plaintext_gateway_port()
    if plaintext_port:
        host = plaintext_gateway_host()
        # An IPv6 literal needs brackets to be told apart from the port separator.
        address = f'[{host}]' if ':' in host else host
        bound = server.add_insecure_port(f'{address}:{plaintext_port}')
        if bound:
            log.LOGGER(
                f'Serving plain gRPC on {address}:{bound} (TLS on {port}).'
            )
        else:
            # Not fatal for peers, but every service launched from now on is handed this
            # port in its __config__ and will find nothing listening, so it must not be
            # silent.
            log.LOGGER(
                f'Could not bind the plaintext gateway port {plaintext_port} '
                f'on {host} -- services will be handed an address that answers nothing. '
                'Free that port, or point network.GATEWAY_PLAINTEXT_PORT at another one '
                '(0 makes services use the TLS port).'
            )

    server.start()

    # Only now can the guest-side probe distinguish "the firewall drops this" from
    # "nothing answers on this port".
    if hidden_mode():
        # The TLS port is on loopback, so a guest cannot reach it and the probe would
        # refuse to start a node that is working as intended. The plaintext port is the
        # one guests use, and it is still checked.
        _verify_plaintext_gateway_port(plaintext_port)
    else:
        _verify_gateway_ports(server, port, plaintext_port)

    # The routing backends and the manager thread start after the checks above (#829). A
    # start that is refused must leave no Tor process and no maintenance work behind.
    # The onion service, then the routing backends (Tor) in the background.
    onion_server = _start_routing(port)

    # Run manager.
    threading.Thread(
        target=manager_thread,
        daemon=True
    ).start()

    # A first set of peers from the reputation ledgers (#494). After the server is up, so
    # that the peers we introduce ourselves to can reach us; on a daemon thread, because
    # it reads an explorer. It never raises, and it has a deadline.
    try:
        from src.manager.ledger_discovery import startup_discovery

        threading.Thread(
            target=startup_discovery, name='ledger-peer-discovery', daemon=True,
        ).start()
    except Exception as e:
        log.LOGGER(f'Could not start the ledger peer discovery: {e}')

    # Measure any per-core benchmark score still at -1 (#459). After the server is up,
    # because the benchmark core service is launched through it; on a daemon thread
    # and fully guarded, so it can neither hold up nor break startup or billing. A node
    # with no `core_services.benchmark` configured starts no thread at all.
    try:
        from src.core_services.benchmark import start_in_background

        start_in_background()
    except Exception as e:
        log.LOGGER(f'Could not start the benchmark measurement: {e}')

    server.wait_for_termination()
