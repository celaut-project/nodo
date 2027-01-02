from __future__ import annotations
import json
import time
import traceback
from typing import Optional, Callable, List, Dict, Sequence

from protos import celaut_pb2 as celaut, celaut_pb2
from protos import registry_pb2
from src.utils import quantities
from src.database import ledger
from src.database.sql_connection import SQLConnection
from src.virtualizers.architecture import get_arch_tag
from src.virtualizers.interface import build, execute, get_configured_virtualizer
from src.virtualizers.selection import select_virtualizer
from src.manager.manager import reserve_instance_name
from src.manager.networks import network_variables
from src.gateway.launcher.failed_start import stops_instance_on_failure
from src.utils import descriptor_blocks, descriptor_file, descriptor_limit, descriptor_store, logger as log, utils
from src.utils import dead_instances, env_record, keyvalue, terms
from src.utils.shared_filesystems import exported_dirs
from src.utils.instance_names import extract_instance_name
from src.utils.utils import from_amount
from src.utils.node_failure import node_failure_in
from src.utils.cost_functions.execution_cost import launch_price_bp, launch_rates, system_scarcity
from src.utils.cost_functions.price_bound import current_bound
from src.utils.cost_functions import offer_honor, start_quote
from src.manager.statement_check import start_quote_detail
from src.virtualizers.interface import resolve_billable_resources
from src.utils.cost_functions.start_funding import (
    StartAmountTooSmall,
    balance_after_build,
    default_balance_mu,
    initial_children_mu,
    minimum_runtime_mu,
    start_build_mu,
)
from src.utils.host_interface import HOST_EXPOSURE_KEY, HostInterfaceUnresolved, resolve_from_config
from src.utils.network import get_free_port
from src.utils.config import ConfigManager
from src.virtualizers.firewall import resolve_slot_transport_protocols


sc = SQLConnection()
env_manager = ConfigManager()


def _serialize_envs(config: Optional[celaut.Configuration],
                    service: Optional[celaut.Service] = None) -> str:
    """Serialize a Configuration's ``environment_variables`` map to JSON text.

    The instance is launched with these envs (see ``execute()``), so persisting them
    lets the node later tell how an instance was configured — e.g. whether a
    source-application was started as a seed signer (``SOURCE_SIGNER_MODE=seed``).
    Values are protobuf ``bytes``; they are decoded as UTF-8 (env vars are text).
    Returns ``None`` when there are no env vars, so the DB column stays NULL.

    **A network variable is public** and is persisted in clear, whatever its name. For
    each other variable, **a secret's value is not persisted**, only its name
    (``env_record.is_secret``).
    The env of a launched service is where the node's wallet goes when a service has to
    sign with it, and this column would otherwise be a second plaintext copy of the
    mnemonic — in a different file from ``config.yaml``, with different permissions, and
    in every backup of the database. For a secret name that divides a share that
    ``service`` exports (``share_env``), a keyed digest is kept (``env_record.digest``):
    the check of a child compares it.
    """
    if config is None or not config.environment_variables:
        return None
    public, compared = set(), set()
    if service is not None:
        public = network_variables(service)
        compared = {d.env for d in exported_dirs(service)}
    envs = {}
    for key, value in keyvalue.items(config.environment_variables):
        if key in public or not env_record.is_secret(key):
            envs[key] = value.decode("utf-8", errors="replace")
        elif key in compared:
            envs[key] = env_record.digest(key, value)
        else:
            envs[key] = env_record.REDACTED
    return json.dumps(envs, sort_keys=True) if envs else ""


def _no_free_address(error: Exception) -> bool:
    """Whether a launch failed because the guest subnet has no free address
    (`microvm.network.deterministic_ip_and_mac`)."""
    return "No available IPs" in str(error)


def _refund(refund_container: List[Callable]) -> None:
    """Give the charge of the start back to the father, if it was taken."""
    try:
        refund_container.pop()()
    except IndexError:
        log.LOGGER('Error refunding the charge.')


def _definition(service: celaut.Service,
                uri_slots: List[celaut.Instance.Uri_Slot]):
    """The definition of an instance of ``service``. Its descriptors depend only on the
    service, not on the addresses of ``uri_slots``."""
    instance = celaut.Instance(api=service.api, uri_slot=uri_slots)
    # The API has the references of the service. The answer gets its own bibliography.
    extras: List[celaut.Descriptor] = []
    descriptor_file.into_catalog_form(instance, descriptor_file.bibliography_of(service), extras)
    # The definition that the node stores has only these two fields.
    definition = celaut_pb2.ServiceInstance(instance=instance)
    return descriptor_blocks.add_bibliography(definition, extras)


def _store_descriptors(service: celaut.Service, refund_container: List[Callable]) -> None:
    """With a limit of the descriptor store (#819), write the files of the definition of the
    instance before its guest runs. A full store then refuses the start while nothing
    runs, and only then the charge can go back. After the guest runs, the charge stays:
    the guest can use what its father paid.

    No row names the files yet. A removal keeps a file for
    ``descriptor_store.GARBAGE_AGE_SECONDS`` from its last write or use. If a file goes
    before the row is written, the node writes it again for the row. A full store then
    stops the instance, with no refund."""
    try:
        store_definition(service)
    except descriptor_store.DescriptorStoreFull:
        _refund(refund_container)
        raise


def _check_descriptors_fit(service: celaut.Service, refund_container: List[Callable]) -> None:
    """With a limit of the descriptor store, refuse the start before the build if the
    descriptors of the definition do not fit (#968). The charge goes back, so a build
    before this check would be free. ``_store_descriptors`` checks again: the store can
    fill during the build."""
    if descriptor_limit.max_bytes() is None:
        return
    try:
        definition = _definition(service, [])
        descriptor_store.check_room(
            definition.lazy_bibliography()
            if isinstance(definition, descriptor_blocks.BlockedMessage)
            else definition.bibliography)
    except descriptor_store.DescriptorStoreFull:
        _refund(refund_container)
        raise
    except Exception as e:
        # The same failure comes again where the definition is stored, and has its effect there.
        log.LOGGER(f"Could not check the size of the descriptors before the build: {e}")


def store_definition(service: celaut.Service) -> None:
    """With a limit of the descriptor store, write the files of the definition of an
    instance of ``service``. Raise only for a full store."""
    if descriptor_limit.max_bytes() is None:
        return
    try:
        definition = _definition(service, [])
        if isinstance(definition, descriptor_blocks.BlockedMessage):
            descriptor_store.compact_blocked(definition)
        else:
            descriptor_store.compact(definition.SerializeToString(), celaut_pb2.ServiceInstance)
    except descriptor_store.DescriptorStoreFull:
        raise
    except Exception as e:
        # The same failure comes again where the definition is stored, and has its effect there.
        log.LOGGER(f"Could not store the descriptors of the definition before the launch: {e}")


def local_execution(
        config: Optional[celaut_pb2.Configuration],
        resources: registry_pb2.Resources,
        father_id: Optional[str],
        father_ip: Optional[str],
        metadata: registry_pb2.Metadata,
        service: celaut.Service,
        service_id: Optional[str],
        refund_container: List[Callable],
        price: Optional[offer_honor.StartPrice] = None,
        on_instance: Optional[Callable[[], None]] = None,
        on_guest: Optional[Callable[[], None]] = None,
        conditions: Optional[Sequence[celaut.Policy]] = None,
) -> celaut_pb2.ServiceInstance:
    """Start the service on this node.

    ``price`` is the load and the bound of the whole launch: those of the offer that the
    caller accepts (#657), or the ones that ``launch_service`` read for the check of the
    amount (#821). Omitted (a direct call), they are the ones of now. ``on_instance`` is
    called when the instance is on record. ``on_guest`` is called when the guest runs,
    before its row is written: from then on the charge stays (#904). ``conditions`` are
    those of the accepted offer; None with no offer, and then they are the ones of now.
    The instance keeps them for all its life.
    """
    requested_instance_name, sanitized_config = extract_instance_name(config)
    config = sanitized_config or celaut_pb2.Configuration()
    instance_name = reserve_instance_name(requested_name=requested_instance_name)
    configured_virtualizer = get_configured_virtualizer()
    log.LOGGER(
        f"Local execution start: service_id={service_id}, father_id={father_id}, "
        f"father_ip={father_ip}, virtualizer={configured_virtualizer}, instance_name={instance_name}"
    )

    #  TODO check this.
    father_id = father_id if father_id else ""
    father_ip = father_ip if father_ip else ""

    # Resolved before the balance is derived, because it selects the memory price the
    # ticks that spend that balance will charge: funding an instance at the scalar
    # rate and then charging it a per-arch one buys a different number of periods than
    # `deposits.DEFAULT_INITIAL_PERIODS` promises.
    service_arch = get_arch_tag(service=service)

    # One reading of the load prices the whole launch. The balance below is funded at
    # the ceilings of this price (the funding sum), and the instance row records this price, which is
    # what the ticks measure the bound from: two readings could differ, and then the
    # funding would not cover the ceiling that the row allows.
    #
    # With a valid offer of this node (#657), the load and the bound are those of the offer:
    # the node keeps the price that it offered until `valid_until`, so the quote of the
    # start is the offer, and the ticks charge at that price.
    #
    # The price bound of this launch (#636), read once: the balance is funded at its
    # ceilings, and the row stores it, so the ticks use it for the whole life of the
    # instance and never the config or the price history of a later moment.
    launch_scarcity, launch_bound = (system_scarcity(), current_bound()) \
        if price is None else price
    launch_bp = launch_price_bp(launch_scarcity)

    # The father paid `initial_mu`, and only that (#563). The build is taken out of it,
    # and what is left is the balance of the instance. A request that carries no amount
    # (a direct call: `launch_service` always sets one) is funded as `launch_service`
    # funds it: `cost` (the build and the builds of the initial children) plus the
    # default balance (#636, 9).
    #
    # Settled before the build, so that a start that does not fit costs nothing: the
    # father is given the whole charge back, and nothing is built for it.
    try:
        build_mu = start_build_mu(metadata=metadata, scarcity=launch_scarcity)
        initial_mu: int = from_amount(config.initial_mu) \
            if config.HasField("initial_mu") \
            else build_mu + initial_children_mu(service, scarcity=launch_scarcity) \
            + default_balance_mu(
                system_resources=resources.at_init,
                service_hash=service_id,
                arch=service_arch,
                service=service,
                scarcity=launch_scarcity,
                bound=launch_bound,
            )
        start_balance_mu: int = balance_after_build(
            initial_mu=initial_mu,
            build_mu=build_mu,
            minimum_mu=minimum_runtime_mu(
                resources=resources,
                service_hash=service_id,
                arch=service_arch,
                service=service,
                scarcity=launch_scarcity,
                bound=launch_bound,
            ),
        )
    except Exception as e:
        # A start that is too small is the caller's figure, and it is not an error of
        # the node. Any other failure here is a reason not to run it, and the charge
        # goes back for the same reason.
        if isinstance(e, StartAmountTooSmall):
            log.LOGGER(f'Rejecting the start of {service_id}: {e}')
        else:
            log.LOGGER(f'Error pricing the start of {service_id}: {e}')
        _refund(refund_container)
        raise

    # The initial end of the declared range. The virtualizer is handed the whole
    # `resources` (both ends): which of them it has to reserve at boot is the
    # backend's business, not the launcher's -- see `virtualizers.interface.execute`.
    initial_system_resources: registry_pb2.Sysresources = resources.at_init

    _check_descriptors_fit(service, refund_container)

    try:
        service_id = build(
            service=service,
            metadata=metadata,
            service_id=service_id,
        )  # If the service is not built, build it.
    except Exception as e:
        log.LOGGER('Error building the service: ' + str(e))
        log.LOGGER(traceback.format_exc())
        # The service can make its own build fail, so the charge stays (#923).
        if node_failure_in(e):
            _refund(refund_container)
        raise
    log.LOGGER(f"Service build ready for execution: service_id={service_id}")

    father_is_local_vmachine = bool(father_id) and sc.internal_instance_exists(id=father_id)
    isolate_internal_children = env_manager.get("network.ISOLATE_INTERNAL_CHILDREN", True)
    is_dev_client = "dev" in father_id and env_manager.get("network.CONSIDER_DEV_AS_INTERNAL", True)
    disabled_outside = env_manager.get("network.DISABLE_EXPOSE_OUTSIDE", False)
    # In case of dev instances, we consider them as internal.
    # If the father is internal, but isolate internal children is disabled, the child should be exposed outside.
    expose_outside: bool = not disabled_outside and not is_dev_client and (
        not father_is_local_vmachine or not isolate_internal_children
    )

    # Which of our own networks (if any) father_ip belongs to. None means father_ip
    # shares no subnet with any of our interfaces -- e.g. a real peer reached over
    # the internet -- which is a different situation from "not exposed" and must
    # not be resolved as if it were our own loopback (see get_network_name).
    resolved_network: Optional[str] = None
    if expose_outside:
        resolved_network = utils.get_network_name(direction=father_ip)
    same_network = resolved_network is not None
    cross_network = expose_outside and not same_network

    # An instance this node's own local client started is internal (above), but the
    # operator may have asked for it to be published on this host's interface too:
    # for a host whose operator's tools run outside the network namespace the node
    # runs in, the internal address answers nothing they can reach. The address comes
    # from explicit configuration only and is never loopback (see
    # utils.host_interface); when none resolves, the instance still runs, internally.
    host_exposure_ip: Optional[str] = None
    if not expose_outside and is_dev_client and env_manager.get(HOST_EXPOSURE_KEY, False):
        if disabled_outside:
            log.LOGGER(
                f"[LOCAL_EXEC] {HOST_EXPOSURE_KEY} is on, but network.DISABLE_EXPOSE_OUTSIDE "
                "wins; the instance stays internal."
            )
        else:
            try:
                host_exposure_ip = resolve_from_config(env_manager.get)
            except HostInterfaceUnresolved as e:
                log.LOGGER(
                    f"[LOCAL_EXEC] ERROR: {HOST_EXPOSURE_KEY} is on, but no host interface "
                    f"address could be resolved: {e}. Set network.EXTERNAL_INTERFACE or "
                    "network.PUBLIC_IP. The instance stays internal; reach it from elsewhere "
                    "with `nodo tunnel`."
                )

    log.LOGGER(
        "Internal child isolation is "
        + ("enabled" if isolate_internal_children else "disabled")
        + (
            f" (father_id={father_id}, father_ip={father_ip}, by_local={not expose_outside}, "
            f"cross_network={cross_network}, host_exposure_ip={host_exposure_ip or 'none'})"
        )
    )

    supported_slot_ports: List[int] = []
    for slot in service.api.slot:
        protocol = resolve_slot_transport_protocols(
            slot,
            logger_fn=log.LOGGER,
            context="[LOCAL_EXEC]",
            bibliography=descriptor_file.bibliography_of(service),
        )
        if not protocol:
            log.LOGGER(
                f"[LOCAL_EXEC] Slot port={slot.port} ignored because it has no host-supported transports."
            )
            continue
        supported_slot_ports.append(slot.port)

    if not supported_slot_ports:
        log.LOGGER(
            "[LOCAL_EXEC] No host-supported API slots found. Service will be started without published URI slots."
        )

    free_port_ranges = env_manager.get("network.FREE_PORTS_RANGE", [])
    # father_ip is on a network of its own: the only address we could ever give it
    # is our own PUBLIC_IP, and that is only worth pairing with a port we believe
    # the operator's router forwards (network.FREE_PORTS_RANGE) -- an OS-assigned
    # ephemeral port is exactly as unreachable to father_ip as our LAN address
    # would be. Neither is auto-detected: the operator states both explicitly.
    configured_public_ip = ""
    if cross_network:
        configured_public_ip = str(env_manager.get("network.PUBLIC_IP", "") or "").strip()

    # Only allocate (and later DNAT) the slots we can actually route to from
    # outside. same_network behaves as before: an OS ephemeral port when
    # FREE_PORTS_RANGE is exhausted or unset is still fine there, since it stays
    # reachable on this node's own network.
    # cross_network with no PUBLIC_IP configured, or with every configured range
    # already taken, leaves the slot out entirely instead of failing the whole
    # launch: a tunnelled request reaches the container directly on its internal
    # address (src/tunneling/rpc_tunnel.py), bypassing this mapping, so nothing
    # needs to be opened on this host for a slot nobody will be told about.
    assigment_ports: Dict[int, int] = {}
    if host_exposure_ip is not None:
        # Every slot or none: a half-published instance would print an endpoint list
        # that silently mixes host and internal addresses.
        try:
            assigment_ports = {
                port: get_free_port(free_port_ranges=free_port_ranges)
                for port in supported_slot_ports
            }
        except RuntimeError as e:
            log.LOGGER(
                f"[LOCAL_EXEC] ERROR: {HOST_EXPOSURE_KEY} is on, but {e}; the instance stays internal."
            )
            host_exposure_ip = None
    publish_on_host = host_exposure_ip is not None
    by_local = not expose_outside and not publish_on_host

    for port in ([] if publish_on_host else supported_slot_ports):
        if not expose_outside:
            assigment_ports[port] = port
        elif cross_network:
            if not configured_public_ip or not free_port_ranges:
                continue
            try:
                assigment_ports[port] = get_free_port(free_port_ranges=free_port_ranges)
            except RuntimeError as e:
                log.LOGGER(f"[LOCAL_EXEC] {e} (slot {port}); leaving it unadvertised.")
        else:
            assigment_ports[port] = get_free_port(free_port_ranges=free_port_ranges)

    log.LOGGER(
        f"Execution network mode: by_local={by_local}, "
        f"assigment_ports={assigment_ports}"
    )

    # The backend is chosen per service by architecture (native -> CH under KVM,
    # foreign-arch -> QEMU/TCG when emulation is enabled). Resolve it here from the
    # same `service` interface.execute() dispatches on, so the `virtualizer` column
    # persisted below matches the backend that actually runs -- lifecycle calls
    # (kill/maintain/firewall) route by that column.
    configured_virtualizer = select_virtualizer(service=service, metadata=metadata)

    # `service_arch` (resolved above, where the initial balance needed it) is
    # persisted on the row below. It selects the memory price when the operator has
    # set one per arch: the maintenance tick prices the *row*, and re-deriving the
    # arch there would mean reading the service off disk once per instance per tick --
    # for a service the instance may well outlive. None when the manifest names an
    # arch this node has no tag for, which is charged the scalar memory price rather
    # than nothing.
    log.LOGGER(
        f"Invoking virtualizer execute: virtualizer={configured_virtualizer}, "
        f"arch={service_arch}, service_id={service_id}, father_id={father_id}"
    )

    # A manifest that names no disk is rejected -- and it is rejected here, before a
    # VM is built and booted for it, rather than after.
    declared_disk_space = int(initial_system_resources.disk_space) \
        if initial_system_resources.HasField("disk_space") else 0
    if not declared_disk_space:
        raise Exception("Disk space is not specified in the system requirements range.")

    # The instance goes into the database while the guest is starting, not when the
    # launch finishes. A guest runs code -- and calls back into the node -- while
    # `execute` is still waiting for its network and applying its firewall rules,
    # and every node_controller call is attributed to its caller by source address.
    # An instance that is not on record yet is a caller the node cannot name, and
    # it used to answer that first call with
    # `Error charging for the resource change of <ip>`: the charge was simply where
    # the missing row surfaced first. The backend calls this the instant the guest
    # becomes able to speak; see `src/virtualizers/ch/execute.py`.
    #
    # `serialized_instance` is the one column that cannot be filled this early: the
    # published URI slots depend on the address the guest was given, which is an
    # argument to this callback. It is stored right after the launch returns.
    #
    # A backend calls this at most once -- `execute` launches exactly one VM per
    # call -- so what it needs to remember is "was it called, and with which id",
    # not a collection.
    registered_id: Optional[str] = None
    # The start receipt of each id that was registered. It is signed before the row of the
    # start is written, so that the row holds its digest (#419), and it is the one that the
    # answer gives.
    start_receipts: dict = {}

    def _reserved_and_most(resolved_resources: registry_pb2.Sysresources, disk_space: int):
        """``(reserved, most)``: what the node reserved, and the most that the instance may
        grow to (its ``at_most``), never below what the node reserved: the floors can raise
        the start above what the manifest declares as its most."""
        reserved = registry_pb2.Sysresources()
        reserved.CopyFrom(resolved_resources)
        reserved.disk_space = int(disk_space)
        declared = resolve_billable_resources(resources.at_most, service_id, service=service) \
            if resources.HasField("at_most") else reserved
        most = registry_pb2.Sysresources(**{
            key: max(int(getattr(reserved, key)), int(getattr(declared, key)))
            for key in start_quote.SHAPE_KEYS})
        return reserved, most

    def _local_quote(resolved_resources: registry_pb2.Sysresources, disk_space: int,
                     on_close: str, closes_at: int) -> dict:
        """``detail.quote`` of the ``start`` movement: the terms that the ticks of this
        instance charge, and the start shape that the node reserved (#652). Empty when it
        cannot be priced: the start goes on, with a quote that nobody can check."""
        try:
            reserved, most = _reserved_and_most(resolved_resources, disk_space)
            terms = start_quote.local_terms(reserved, most, launch_bp, launch_bound,
                                            service_arch, on_close, closes_at)
            return start_quote_detail(terms, start_quote.shape_of(reserved))
        except Exception as e:
            log.LOGGER(f"Cannot write the quote of the start of {service_id}: {e}")
            return {}

    def _register_instance(
            vmachine_id: str,
            vmachine_ip: str,
            resolved_resources: registry_pb2.Sysresources,
            kernel_hash: str = "",
            device_chips: Sequence[str] = (),
    ) -> None:
        nonlocal registered_id
        if on_guest is not None:
            on_guest()
        # The receipt names what the node reserved: the resolved resources, the guest
        # kernel and the chips attached at the start (#419).
        # The facts of the guest kernel and of the device models are not written yet
        # (contract/PENDING.md): no virtualizer gives them in the form of their formals.
        start_receipts[vmachine_id] = _start_receipt(
            token=vmachine_id, service_id=service_id, config=config, initial_mu=initial_mu,
            resources=resolved_resources,
            disk_shares=quantities.has_disk_with_shares(service),
        )
        # Disk follows the resolved figure: `at_init.disk_space`, shares included, or
        # the image of a read-only rootfs with no shares. The manifest is
        # only the fallback for a virtualizer that does not report disk back.
        disk_space = int(resolved_resources.disk_space) or declared_disk_space
        if disk_space != declared_disk_space:
            log.LOGGER(
                f"Instance {vmachine_id} holds {disk_space} bytes of disk against a declared "
                f"{declared_disk_space}; billing the resolved figure."
            )
        # Every resource the instance holds, not just its disk: these columns are
        # what the maintenance tick prices it by, so a field left unrecorded is a
        # resource billed as zero for the instance's whole life. The compute and
        # memory figures come from `resolved_resources` -- what the virtualizer
        # actually reserved, floors applied -- never from a second, defaults-free
        # re-read of the manifest (#249).
        # The conditions of the offer of this start, or with no offer the ones of an
        # offer of now. The row keeps them for all the life of the instance.
        kept = terms.kept_terms(terms.node_terms(None)["conditions"]
                                if conditions is None else conditions)
        launch_on_close = kept["launch_on_close"]
        launch_closes_at = terms.next_close(terms.parse_spans(kept["launch_schedule"]),
                                            time.time())
        sc.add_local_instance(
            father_id=father_id,
            container_id=vmachine_id,
            name=instance_name,
            container_ip=vmachine_ip,
            balance_mu=start_balance_mu,
            serialized_instance=None,
            service_id=service_id,
            virtualizer=configured_virtualizer,
            disk_space=disk_space,
            envs=_serialize_envs(config, service),
            mem_limit=int(resolved_resources.mem_limit),
            cpu_period=int(resolved_resources.cpu_period),
            cpu_quota=int(resolved_resources.cpu_quota),
            arch=service_arch,
            launch_bp=launch_bp,
            # The rates of the quote that the start signs below.
            launch_rates=launch_rates(service_arch),
            launch_bound=launch_bound,
            # The conditions of the instance (#344), and the close that its quote says.
            launch_closes_at=launch_closes_at,
            **kept,
            # The most disk that the instance may hold with its shares (#661): the tick
            # holds it to this, and the quote of its start is made at it.
            max_disk_space=_max_disk(resolved_resources, disk_space),
            # What the father paid, and the build taken from it (#570). The start
            # names the execution as its receipt does (#419), and holds the quote of
            # this node for the instance, which the statement then signs (#652).
            movements=(
                ledger.Movement(ledger.START, initial_mu,
                                detail={**(execution_cause(vmachine_id,
                                                           start_receipts[vmachine_id]) or {}),
                                        **_local_quote(resolved_resources, disk_space,
                                                       launch_on_close, launch_closes_at)}
                                or None),
                ledger.Movement(ledger.BUILD, -build_mu),
            ),
        )
        registered_id = vmachine_id
        if on_instance is not None:
            on_instance()

    def _max_disk(resolved_resources: registry_pb2.Sysresources, disk_space: int) -> Optional[int]:
        try:
            return int(_reserved_and_most(resolved_resources, disk_space)[1].disk_space) or None
        except Exception as e:
            log.LOGGER(f"Cannot tell the most disk of {service_id}: {e}")
            return None

    _store_descriptors(service, refund_container)

    # Execute virtualizer process.
    try:
        try:
            vmachine_id, vmachine_ip, resolved_resources = execute(
                assigment_ports=assigment_ports,
                by_local=by_local,
                service_id=service_id,
                service=service,
                config=config,
                system_resources=resources,
                father_id=father_id,
                register_instance=_register_instance,
                on_guest=on_guest,
            )
        except Exception as e:
            # Every address of the guest subnet is taken. One held by a suspended
            # instance that nobody pays for goes before this launch is refused (F4 of
            # the review of #595), and the launch is tried once more.
            if registered_id or not _no_free_address(e):
                raise
            from src.manager.maintain import reclaim_suspended_address

            if not reclaim_suspended_address():
                raise
            log.LOGGER("Retrying the launch on the address of a deleted suspended instance.")
            vmachine_id, vmachine_ip, resolved_resources = execute(
                assigment_ports=assigment_ports,
                by_local=by_local,
                service_id=service_id,
                service=service,
                config=config,
                system_resources=resources,
                father_id=father_id,
                register_instance=_register_instance,
                on_guest=on_guest,
            )
    except Exception:
        # A launch that failed after the guest started leaves a row for an instance that
        # nobody can reach, so it must not be billed. The backend has torn the VM down, or
        # it could not and kept its runtime state: the janitor then tries again, which it
        # does only for an instance with no live row (#949).
        if registered_id:
            log.LOGGER(f"Launch failed after registering {registered_id}; marking it dead.")
            sc.mark_local_killed(id=registered_id, reason=dead_instances.LAUNCH_FAILED)
        raise
    log.LOGGER(f"Virtualizer execute returned: vmachine_id={vmachine_id}, vmachine_ip={vmachine_ip}")

    # Resolve slots
    uri_slots: List[celaut.Instance.Uri_Slot] = []
    # The instance exists: a failure from here stops it (#830).
    with stops_instance_on_failure(vmachine_id):
        # get the host ip to be published for this instance. If the instance doesn't require to be exposed, publish the vmachine_ip, otherwise publish the local IP of this node.:
        if publish_on_host:
            _ip = host_exposure_ip
        elif not expose_outside:
            _ip = vmachine_ip
        elif same_network:
            _ip = utils.get_local_ip_from_network(
                network=resolved_network,
                allow_link_local=False,
            )
        elif configured_public_ip:
            _ip = configured_public_ip
        else:
            _ip = None
            log.LOGGER(
                "[LOCAL_EXEC] father is on a different network and network.PUBLIC_IP is not "
                "configured; no address will be advertised -- the caller must use the service tunnel."
            )

        log.LOGGER(
            f"Preparing published URI slots: resolved_network={resolved_network}, "
            f"cross_network={cross_network}, advertised_ip={_ip or 'none'}, "
            f"father IP={father_ip if father_ip else 'N/A'}"
        )

        for internal in supported_slot_ports:
            uri_slot = celaut.Instance.Uri_Slot()
            uri_slot.internal_port = internal

            external = assigment_ports.get(internal)
            if _ip is not None and external is not None:
                uri_slot.uri.append(
                    celaut.Uri(
                        ip=_ip,
                        port=external
                    )
                )
                log.LOGGER(
                    f"Published URI mapping: internal_port={internal}, advertised={_ip}:{external}, "
                    f"vmachine_ip={vmachine_ip}, by_local={by_local}"
                )
            else:
                log.LOGGER(
                    f"[LOCAL_EXEC] Slot {internal} has no advertisable address; the caller must tunnel it."
                )
            uri_slots.append(uri_slot)

        service_instance = _definition(service, uri_slots)

        # The row itself was written while the guest was booting (`_register_instance`);
        # what is left is the definition, which needed the address the guest got.
        if registered_id != vmachine_id:
            # A backend that ignored the callback -- there is none today, but the
            # parameter is optional. Late is better than never, and it keeps one insert
            # in one place.
            log.LOGGER(
                f"Virtualizer did not register {vmachine_id} while it booted; recording it now."
            )
            _register_instance(vmachine_id, vmachine_ip, resolved_resources)
        sc.set_local_instance_definition(
            id=vmachine_id, serialized_instance=descriptor_blocks.to_store(service_instance)
        )
        log.LOGGER(
            f"Instance provisioned in DB: vmachine_id={vmachine_id}, virtualizer={configured_virtualizer}, "
            f"uri_slots={len(uri_slots)}"
        )
    
        service_instance.token = vmachine_id
        attach_receipt(service_instance, start_receipts.get(vmachine_id))
        return service_instance


def attach_receipt(service_instance: celaut_pb2.ServiceInstance, start) -> None:
    """Put the signed start receipt and the salt of its ``envs_digest`` in the answer
    (``ServiceInstance.receipt`` and ``envs_salt``), or clear both with no receipt."""
    if start is None:
        service_instance.ClearField("receipt")
        service_instance.envs_salt = b""
        return
    service_instance.receipt.CopyFrom(start.signed)
    service_instance.envs_salt = bytes(start.salt)


def execution_cause(token: str, receipt=None) -> Optional[dict]:
    """The cause of the ``start`` movement of ``token``: its execution name (#419), the
    name that its receipts carry, and with ``receipt`` the digest of the signed ``start``
    receipt, so that the signed chain commits to the signed receipt. None if this node has
    no identity key."""
    from src.identity import execution_receipt
    name = execution_receipt.node_execution_name(token)
    if not name:
        return None
    cause = {"execution_name": name}
    if receipt is not None:
        signed = getattr(receipt, "signed", receipt)
        cause["receipt_digest"] = execution_receipt.receipt_digest(signed)
    return cause


def _start_receipt(token: str, service_id: Optional[str],
                   config: celaut_pb2.Configuration,
                   initial_mu: int,
                   resources: Optional[registry_pb2.Sysresources] = None,
                   facts: Sequence[celaut_pb2.Policy] = (),
                   disk_shares: bool = False):
    """The signed start receipt (#419) and its salt (``execution_receipt.Start``), or None.

    ``config`` is the Configuration the service got, after ``extract_instance_name``
    took out the reserved instance-name key. The digest covers the raw bytes of every
    value, secrets too: it is salted, and the values never leave the node in it.

    ``delegate_execution`` uses it too, with the alias as the token: the client does
    not know about the delegation, so this node signs as the executor. It gives no
    ``resources`` and no ``facts``: the peer reserved them, and this node does not
    attest what it did not do (``StartReceipt.reserved``).

    A ``service_id`` that is empty or not hex gives no receipt and a warning: a signed
    receipt with no service in it fails every check. A receipt that cannot be built
    does not fail the start: the instance runs and is billed, and the client gets no
    receipt, which is what it can hold against the node.
    """
    from src.identity import execution_receipt
    from src.utils.hashing import get_configured_hash_id
    try:
        service_id_bytes = bytes.fromhex(service_id or "")
    except ValueError:
        service_id_bytes = b""
    if not service_id_bytes:
        log.LOGGER(f"WARNING: no start receipt for {token}: the service_id "
                   f"{service_id!r} is not a hex hash.")
        return None
    try:
        return execution_receipt.start_receipt(
            token=token,
            service_id=celaut_pb2.Hash(
                type=get_configured_hash_id(), value=service_id_bytes,
            ),
            envs=keyvalue.to_dict(config.environment_variables),
            initial_mu=initial_mu,
            resources=resources, 
            facts=facts, 
            disk_shares=disk_shares,
        )
    except Exception as e:
        log.LOGGER(f"WARNING: no start receipt for {token}: {e}")
        return None
