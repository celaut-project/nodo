from __future__ import annotations
from functools import partial
from typing import Callable, List, Optional, Tuple
import time
import traceback

from src.utils import descriptor_blocks, descriptor_file, quantities
from protos import celaut_pb2 as celaut, celaut_pb2
from protos import registry_pb2
from src.gateway.nothing_ran import StartOutcome
from src.balancers.execution_balancer.execution_balancer import execution_balancer, estimate_cost_on_peer
from src.gateway.launcher.delegate_execution.delegate_execution import delegate_execution
from src.gateway.launcher.failed_start import InstanceStillRuns, stops_instance_on_failure
from src.gateway.launcher.local_execution.local_execution import local_execution
from src.database import ledger
from src.manager.manager import bind_child_token, refund_child_start, replace_child_start, descends_from_dev_client, spend_mu
from src.manager.networks import NetworkAuthorizationError, refuse_wider_child
from src.utils import activity_window, demand_history, keyvalue, terms, utils, logger as log
from src.utils.partial_service import is_partial
from src.utils.tools.recursion_guard import RecursionGuard
from src.utils.utils import from_amount, to_amount
from src.database.sql_connection import SQLConnection
from src.virtualizers.firewall import allow_connection_to_instance
from src.utils.cost_functions.architecture_resources import executes_locally
from src.utils.cost_functions import offer_honor, peer_quotes
from src.utils.cost_functions import price_bound
from src.utils.cost_functions.delegated_price import covers, own_build_of, own_price, peer_build_mu
from src.utils.cost_functions.start_funding import (
    StartAmountTooSmall,
    balance_after_build,
    default_balance_mu,
    initial_children_mu,
    minimum_runtime_mu,
    start_build_mu,
)
from src.utils.cost_functions.generate_estimated_cost import generate_estimated_cost
from src.utils.cost_functions.resource_availability import get_resource_availability
from src.utils.cost_functions.workload_admission import (
    evaluate_possible_environment_workloads,
    evaluate_start_funding,
)
from src.virtualizers.architecture import UnsupportedArchitectureException, get_arch_tag
from src.utils.network_policy import enforce_network_policy, hidden_mode_rejection, tor_egress_unready_reason
from src.manager.shares import ShareAuthorizationError, authorize_network_shares, authorize_shares
from src.manager.share_location import LOCAL, ShareLocationConflict, locate_network_shares
from src.utils.shared_filesystems import (check_disk_descriptor, declarations_for_service,
                                         service_requires_parent_colocation)
from src.virtualizers.microvm import paths as vm_paths, share_images, virtiofsd
from src.virtualizers.microvm.network import firewalld_refusal
from src.virtualizers.microvm.virtiofs import shared_fs_base_dir
from src.utils.short_key import short_key
from src.utils.node_failure import node_failure_in
from src.utils.descriptor_store import full_in

sc = SQLConnection()

# The forced-peer hint that pins a launch to THIS node instead of a peer: the balancer's
# own name for the local candidate. A peer id is a public key in hex, so no peer can be
# called this. Set by a measurement that is only meaningful here -- the benchmark core
# service (src/core_services/benchmark.py) scores the node that runs it, and a peer that
# won the cost comparison would hand back that peer's numbers as ours.
FORCED_LOCAL = 'local'


def _detect_local_preflight_failure(
        service: celaut.Service,
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
) -> Optional[str]:
    # A node that runs nothing itself has no local failure to explain: it never tried
    # to run the service here, and "local preflight: insufficient resources" in the
    # error would send the operator looking at a machine that was never asked.
    if not executes_locally():
        return None
    try:
        estimated_cost = generate_estimated_cost(
            resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
            metadata=metadata,
            config=configuration,
            arch=get_arch_tag(service=service),
            service=service,
        )
        if estimated_cost:
            return None

        availability = get_resource_availability(
            quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)), arch=get_arch_tag(service=service)
        )
        return availability.get("reason") or "Local execution was rejected due to insufficient resources."
    except UnsupportedArchitectureException as exc:
        return str(exc)
    except Exception as exc:
        return f"Local preflight failed with {type(exc).__name__}: {exc}"


def _format_launch_failure(
        service_id: Optional[str],
        launch_failures: list[str],
        local_preflight_failure: Optional[str] = None,
) -> str:
    details = []
    if local_preflight_failure:
        details.append(f"local preflight: {local_preflight_failure}")
    details.extend(launch_failures)

    if not details:
        return (
            f"Unable to launch service {service_id}: no eligible local executor or peer "
            f"was available at this time."
        )

    return f"Unable to launch service {service_id}. Attempt details: {' | '.join(details[:8])}"


def _mu(amount: celaut_pb2.Amount) -> int:
    """An amount as a whole number of MU. An unset one reads as zero."""
    return int(amount.n or 0)


def _own_children_mu(service: celaut.Service) -> int:
    """The builds of the initial children of the service at the price of this node.

    Read once per launch: ``own_price`` puts it in the cost, and ``_delegation_terms``
    takes the same figure out again to get the build of this node alone (#538). A figure
    that cannot be read is 0, as for a service with no initial children.
    """
    try:
        return int(initial_children_mu(service))
    except Exception as e:
        log.LOGGER(f"Could not price the initial children of the service: {e}")
        return 0


def _own_price(service: celaut.Service, metadata: registry_pb2.Metadata,
               configuration: celaut_pb2.Configuration,
               children_mu: int = 0) -> Optional[celaut_pb2.EstimatedCost]:
    """What this node charges for the service when a peer runs it (#577), or None if it
    cannot price it: then no peer is covered, and only the local node is a candidate.

    ``children_mu`` is ``_own_children_mu`` of the service: the cost includes it."""
    try:
        return own_price(
            metadata=metadata, configuration=configuration,
            resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
            arch=get_arch_tag(service=service), service=service,
            children_mu=children_mu,
        )
    except Exception as e:
        log.LOGGER(f"Could not price the service for a peer: {e}")
        return None


def _client_charge_mu(peer: str, estimated_cost: celaut_pb2.EstimatedCost,
                      configuration: celaut_pb2.Configuration,
                      requested: bool = True,
                      own: Optional[celaut_pb2.EstimatedCost] = None) -> int:
    """What the father pays at the start, in MU: its ``initial_mu``, and nothing else (#563).

    The build is taken out of this amount. It is not added to it. So the most that the
    start can cost the father is this figure, and the father does not add the build to
    its own estimate.

    ``requested`` says whether the father set the amount. If it did, the amount is
    ``configuration.initial_mu`` as it is, and a candidate that it does not fund is
    skipped (``_funding_failure``). If it did not, the node funds the start with the
    ``cost`` of its own price (the builds, of the service and of its initial children)
    plus the default balance, which ``configuration.initial_mu`` holds
    (``start_funding.default_balance_mu``, #636, 9). It is the same for ``local`` and for
    a peer (#577): ``own`` is the price of this node, and the quote of a peer is not part
    of it.
    """
    if requested:
        return _mu(configuration.initial_mu)
    return from_amount((estimated_cost if peer == 'local' else own).cost) \
        + _mu(configuration.initial_mu)


def _delegation_terms(estimated_cost: celaut_pb2.EstimatedCost,
                      own: celaut_pb2.EstimatedCost,
                      own_children_mu: int = 0) -> tuple[int, int]:
    """The build of this node, and what the peer takes before the balance, in local MU.

    The first comes out of what the father paid, and the second out of what this node
    sends the peer. The ``cost`` of both prices is the build plus the builds of the
    initial children (#538), with no balance (#636, 9). The child is charged only the
    build of this node: ``own_children_mu`` is the figure that its price put in for the
    children, and those MU go to the peer with the balance. The peer builds the children
    itself, so its part is its whole ``cost``. This node pays the rest of the build of the
    peer out of its own build (``_build_paid_to_peer``).
    """
    return own_build_of(own, own_children_mu), peer_build_mu(estimated_cost)


def _build_paid_to_peer(own_build: int, peer_build: int, own_children_mu: int = 0) -> int:
    """The part of the build of this node that it sends the peer with the balance, in
    local MU.

    The father pays the build of this node, and the peer takes its own build from what
    it gets. The builds of the initial children already go to the peer with the balance
    (``own_children_mu``). This node pays the rest of the build of the peer out of its own
    build, so the balance of the father does not pay it. The margin of the delegation is
    what this node keeps: ``own_build`` less this figure. ``covers`` makes sure that it
    is not negative, and the figure is never more than ``own_build``: this node does not
    pay out more than it charges, also for a peer that it does not cover
    (``force_execution``).
    """
    return min(max(int(own_build), 0),
               max(int(peer_build) - max(int(own_children_mu), 0), 0))


def _peer_period_mu(estimated_cost: celaut_pb2.EstimatedCost) -> int:
    """One maintenance period of a peer, as it quoted it, in local MU: the funding sum
    of one period (``price_bound.funding_sum_mu``) at the bound of its quote, read
    strictly. 0 for a quote with no ``init_maintenance_cost``."""
    if not estimated_cost.HasField("init_maintenance_cost"):
        return 0
    return price_bound.funding_sum_mu(
        _mu(estimated_cost.init_maintenance_cost),
        int(estimated_cost.maintenance_seconds_loop),
        price_bound.of_quote(estimated_cost, source=" in the quote of a peer"),
        1,
    )


def _funding_failure(
        peer: str,
        estimated_cost: celaut_pb2.EstimatedCost,
        configuration: celaut_pb2.Configuration,
        initial_mu: int,
        service: celaut.Service,
        metadata: registry_pb2.Metadata,
        service_id: Optional[str],
        arch: Optional[str],
        own: Optional[celaut_pb2.EstimatedCost] = None,
        own_children_mu: int = 0,
        price: Optional[offer_honor.StartPrice] = None,
) -> Optional[str]:
    """Why ``initial_mu`` does not start the service on this candidate, or None if it does.

    Checked before the father is charged, so a start that does not fit charges nothing.
    The build of this node must fit, and what is left must pay one maintenance period
    (``start_funding``). For a peer these are the build and the period of ``own``, the
    price of this node for a delegated instance, and what is left must also fund the
    build, the starts of the initial children and a period of the peer, as it quoted
    them: it sets its own build and its own price at the start, and it applies the whole
    rule itself. A peer that rejects the
    start for a small amount is not at fault, and this node does not lower its
    reputation for that.

    ``price`` is the price of the launch, which ``local_execution`` gets too (#821): so a
    start on this node that does not fit is refused here, before the charge. Omitted, it is
    the price of now.
    """
    try:
        if peer == 'local':
            scarcity, bound = offer_honor.price_of_now() if price is None else price
            balance_after_build(
                initial_mu=initial_mu,
                build_mu=start_build_mu(metadata=metadata, scarcity=scarcity),
                minimum_mu=minimum_runtime_mu(
                    resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
                    service_hash=service_id,
                    arch=arch,
                    service=service,
                    scarcity=scarcity,
                    bound=bound,
                ),
            )
        else:
            if own is None:
                return "this node could not price the service, so no peer is covered"
            own_build, peer_build = _delegation_terms(estimated_cost, own, own_children_mu)
            balance_mu = balance_after_build(
                initial_mu=initial_mu, build_mu=own_build,
                minimum_mu=_mu(own.init_maintenance_cost),
            )
            # This node sends the peer the balance and the part of its build that pays
            # the build of the peer, and the peer applies its own rule to it.
            balance_after_build(
                initial_mu=balance_mu + _build_paid_to_peer(
                    own_build, peer_build, own_children_mu),
                build_mu=peer_build,
                # One period as the peer quoted it: the funding sum of one period at
                # its bound (#636). The peer checks the same sum at the start.
                minimum_mu=_peer_period_mu(estimated_cost),
            )
    except StartAmountTooSmall as e:
        return str(e)
    return None


class StricterPeer(Exception):
    """A peer has a condition that is stricter than those of the client (#979)."""


def _refuse_stricter(peer: str, quote: celaut_pb2.EstimatedCost,
                     client: celaut_pb2.EstimatedCost) -> None:
    """Raise ``StricterPeer`` when ``quote``, of ``peer``, has a condition that is stricter
    than ``client``, the terms that the client has from this node."""
    stricter = terms.stricter_than(quote, client)
    if stricter:
        raise StricterPeer(f"peer {short_key(peer)} is stricter than this node: {stricter}")


def _claim_offer(
        peer: str,
        estimated_cost: celaut_pb2.EstimatedCost,
        service: celaut.Service,
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
        client: celaut_pb2.EstimatedCost,
) -> Tuple[celaut_pb2.EstimatedCost, Optional[celaut_pb2.Signed], bool]:
    """``(quote, offer, send)``: the quote of ``peer`` for this launch, the same quote as
    the peer signed it, and whether it goes with the start as an offer. No offer goes with
    two starts (#821).

    ``client`` has the terms that the client has from this node. ``StricterPeer`` is raised
    when a condition of the peer is stricter (#979): also in a quote that does not commit
    the peer, and in a new quote that this launch cannot take.

    The quotes are remembered and used for more than one launch, and the peer keeps the
    price of an offer for one start. When another launch took the offer, the peer is asked
    for a new one: one more call, and only to the peer that was selected. When the peer
    gives no new offer, the quote stays and no offer goes with the start: the start has the
    price of the peer at that time. The caller compares the returned quote by identity: a
    new one has its own price.
    """
    offer = peer_quotes.signed(peer, estimated_cost)
    _refuse_stricter(peer, estimated_cost, client)
    if offer is None or peer_quotes.claim(peer, offer):
        return estimated_cost, offer, True
    asked = estimate_cost_on_peer(
        peer_id=peer,
        resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
        metadata=metadata,
        configuration=configuration,
        new_offer=True,
    )
    if asked is not None:
        _refuse_stricter(peer, asked, client)
        new = peer_quotes.signed(peer, asked)
        if new is not None and peer_quotes.claim(peer, new):
            return asked, new, True
    log.LOGGER(f"Peer {short_key(peer)} gave no new offer: the start goes with none.")
    return estimated_cost, offer, False


def _held_price(
        held: offer_honor.HeldOffer,
        service: celaut.Service,
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
        service_id: Optional[str],
) -> offer_honor.StartPrice:
    """The price of the whole launch: that of the offer in ``configuration``, when it is
    valid for this start and no other start has it, or else the price of now.

    Read one time, before the check of the amount (#821). The offer leaves the
    configuration: it is for this node, and not for its peers or for the instance.
    """
    price = None
    if configuration.HasField("offer"):
        offer = celaut_pb2.Signed()
        offer.CopyFrom(configuration.offer)
        configuration.ClearField("offer")
        try:
            price = held.take(
                offer, service_id=service_id, metadata=metadata, config=configuration,
                resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
                arch=get_arch_tag(service=service), service=service,
            )
        except Exception as e:
            # A service that this node cannot run can still run on a peer.
            log.LOGGER(f"Offer of the start ignored: {e}")
    return offer_honor.price_of_now() if price is None else price


def _force_delegate(
        forced_peer: str,
        service: celaut.Service,
        service_id: str,
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
        father_id: str,
        father_ip: str,
        recursion_guard_token: str,
        share_nodes: Optional[List[str]] = None,
        initial_mu_requested: bool = True,
        outcome: Optional[StartOutcome] = None,
        client: Optional[celaut_pb2.EstimatedCost] = None,
) -> celaut_pb2.ServiceInstance:
    """`nodo force_execution`'s bypass: delegate straight to `forced_peer`, with
    no comparison against `local` or any other peer, and no cheapest-first
    fallback if it fails. Still runs the same cost accounting a
    balancer-selected candidate would (`estimate_cost_on_peer`, `spend_mu`,
    `delegate_execution`'s own `balance_on_other_peer` check) -- only peer
    *selection* is skipped, not the economics of running the service. A peer with a
    condition that is stricter than ``client`` (``terms.client_terms``, those of now when
    not given) is refused too (#979).
    """
    if not sc.peer_exists(forced_peer):
        raise Exception(f"force_execution: peer '{forced_peer}' is not connected (see `nodo peers`).")

    if service_requires_parent_colocation(service):
        raise Exception(
            f"force_execution: service {service_id} inherits a shared filesystem from "
            f"its parent and must run on the local node; it cannot be forced onto peer "
            f"'{forced_peer}'."
        )

    if share_nodes and forced_peer not in share_nodes:
        raise Exception(
            f"force_execution: service {service_id} is a member of a network share "
            f"held on {', '.join(share_nodes)}; it cannot be forced onto peer '{forced_peer}'."
        )

    log.LOGGER(f"force_execution: bypassing the balancer, delegating straight to peer {short_key(forced_peer)}.")

    estimated_cost = estimate_cost_on_peer(
        peer_id=forced_peer,
        resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
        metadata=metadata,
        configuration=configuration,
    )
    if estimated_cost is None:
        raise Exception(
            f"force_execution: peer '{forced_peer}' did not return a cost estimate "
            f"for service {service_id} (unreachable, or it doesn't have the service)."
        )

    # The father pays `initial_mu`, and the build of this node comes out of it (#563).
    # Nothing is charged for an amount that does not fit.
    own_children_mu = _own_children_mu(service)
    own = _own_price(service, metadata, configuration, own_children_mu)
    if own is None:
        raise Exception(f"force_execution: this node could not price service {service_id}.")
    initial_mu = _client_charge_mu(
        forced_peer, estimated_cost, configuration, requested=initial_mu_requested, own=own,
    )
    funding_failure_of = partial(
        _funding_failure, peer=forced_peer, configuration=configuration,
        initial_mu=initial_mu, service=service, metadata=metadata, service_id=service_id,
        arch=get_arch_tag(service=service), own=own,
        own_children_mu=own_children_mu,
    )
    funding_failure = funding_failure_of(estimated_cost=estimated_cost)
    if not funding_failure:
        claimed = _claim_offer(forced_peer, estimated_cost, service, metadata, configuration,
                               terms.client_terms() if client is None else client)
        if claimed[0] is not estimated_cost:
            # The price of a new offer can be different.
            funding_failure = funding_failure_of(estimated_cost=claimed[0])
        estimated_cost, peer_offer, send_offer = claimed
    if funding_failure:
        raise Exception(f"force_execution: {funding_failure}")

    own_build_mu, peer_build_value = _delegation_terms(estimated_cost, own, own_children_mu)
    refund_container = []
    start_charge = []
    if not spend_mu(
            id=father_id,
            amount_mu=initial_mu,
            refund_function_container=refund_container,
            kind=ledger.CHILD_START,
            movement=start_charge,
    ):
        raise Exception(f"force_execution: error charging {father_id}.")
    if outcome is not None:
        outcome.charged(refund_container)

    paid_configuration = celaut_pb2.Configuration()
    paid_configuration.CopyFrom(configuration)
    paid_configuration.initial_mu.CopyFrom(to_amount(initial_mu))
    instance = delegate_execution(
        service_id=service_id,
        peer=forced_peer,
        father_id=father_id,
        metadata=metadata,
        config=paid_configuration,
        recursion_guard_token=recursion_guard_token,
        refund_container=refund_container,
        father_ip=father_ip,
        own_build_mu=own_build_mu,
        peer_build_mu=peer_build_value,
        build_paid_mu=_build_paid_to_peer(own_build_mu, peer_build_value, own_children_mu),
        service=service,
        peer_quote=peer_offer,
        send_offer=send_offer,
    )
    with stops_instance_on_failure(instance.token):
        bind_child_token(start_charge, instance.token, service_id=service_id)

        # Mirrors the same post-delegation firewall step the balancer-driven loop
        # below runs for a delegated instance (see launch_service).
        if "rundev" not in father_id and sc.internal_instance_exists(id=father_id):
            try:
                if not allow_connection_to_instance(vmachine_id=father_id, instance=instance.instance,
                                                    bibliography=descriptor_blocks.read_bibliography(instance)):
                    log.LOGGER(
                        f"Firewall allow_connection_to_instance failed for parent instance {father_id}"
                    )
            except Exception as e:
                log.LOGGER(f"Exception blocking firewall rules to {father_id} for the dependency {service_id}")
                raise e

    return instance


class _Charge:
    """One ``child_start`` of the father, and whether it stays."""

    def __init__(self, amount_mu: int, refund_container: list, movement: list,
                 detail: Optional[dict] = None):
        self.amount_mu = amount_mu
        self.movement = movement  # For `bind_child_token`.
        self.detail = detail
        self.given_back = False
        self.can_go_back = bool(refund_container)  # `spend_mu` puts the function.
        self.refund_container: list = []  # What the attempt gets, to give it back.
        if self.can_go_back:
            give_back = refund_container.pop()

            def tracked() -> bool:
                done = give_back()
                self.given_back = self.given_back or bool(done)
                return done

            self.refund_container.append(tracked)

    def refund(self) -> bool:
        """Give back what stays charged now: ``replace`` can change the first charge."""
        if self.given_back or not self.can_go_back:
            return False
        self.given_back = refund_child_start(self.movement, self.amount_mu)
        return self.given_back

    def replace(self, amount_mu: int) -> bool:
        """Change what stays charged to ``amount_mu``, in one step. False if the earlier
        charge stays as it was."""
        if amount_mu == self.amount_mu:
            return True
        movement = replace_child_start(self.movement, self.amount_mu, amount_mu, self.detail)
        if movement is None:
            return False
        self.amount_mu, self.movement = amount_mu, movement
        return True


def _charge_father(father_id: str, amount_mu: int, start_ref: Optional[str],
                   outcome: Optional[StartOutcome]) -> Optional[_Charge]:
    """Take the ``child_start`` of one candidate. None if the father cannot pay it."""
    refund_container = []
    # The child does not exist yet, so its token is set on the row once it does
    # (`bind_child_token`).
    movement = []
    detail = {"start_ref": start_ref} if start_ref else None
    if not spend_mu(
            id=father_id,
            amount_mu=amount_mu,
            refund_function_container=refund_container,
            kind=ledger.CHILD_START,
            detail=detail,
            movement=movement,
    ):
        return None
    if outcome is not None:
        outcome.charged(refund_container)
    return _Charge(amount_mu, refund_container, movement, detail)


def launch_service(
        service: celaut.Service,
        metadata: registry_pb2.Metadata,
        father_ip: str,
        father_id: Optional[str] = None,
        service_id: str = None,
        configuration: Optional[celaut_pb2.Configuration] = None,
        recursion_guard_token: str = None,
        recursion_guard_hops: Optional[int] = None,
        start_ref: Optional[str] = None,
        outcome: Optional[StartOutcome] = None,
) -> celaut_pb2.ServiceInstance:
    """Start the service here or on a peer, for ``father_id``.

    ``start_ref`` is the StartReference of the request, in hex (#578). The
    ``child_start`` of each candidate carries it, so that the father can tell which of
    its requests each start comes from. ``outcome`` counts the charges that this launch
    keeps (#852).

    When no candidate starts the service, the charge stays, unless each failure that
    left it is known to be the node's own (``NodeFailure``, #923). Then the node gives it
    back.

    The father pays once for one request (#904). When a guest possibly ran, the charge
    stays and no other candidate is tried. When a charge stays and no guest ran, it stays
    while the other candidates are tried, and it becomes the charge of the candidate that
    starts the service or possibly ran it. A dearer candidate takes its charge before
    the start, so that the father has the difference, and gives back the difference if it
    leaves no charge. Each change is one transaction.
    """

    with RecursionGuard(
            token=recursion_guard_token,
            generate=bool(father_id),  # Use only if is from outside.
            remaining_hops=recursion_guard_hops,
    ) as recursion_guard_token, offer_honor.HeldOffer() as held_offer:

        # A local instance cannot start a child with more network than it has. Before
        # any charge, build or delegation, and by its address: `father_id` is what the
        # request says.
        caller_instance = sc.get_local_instance_id_by_uri(father_ip) \
            if service.network and father_ip else None
        try:
            refuse_wider_child(
                service=service, instance_id=caller_instance, client_id=father_id,
                env=keyvalue.to_dict(configuration.environment_variables) if configuration else {})
        except NetworkAuthorizationError as e:
            log.LOGGER(f"Refusing to launch service {service_id}: {e}")
            raise Exception(f"Unable to launch service {service_id}: {e}") from e

        # Check father id.
        if not father_id:
            father_id = sc.get_local_instance_id_by_uri(father_ip)
            if not father_id:
                raise Exception('Client id not provided.')
            else:
                log.LOGGER(f"Service launch request made by the service {father_id}.")
        else:
            log.LOGGER(f"Service launch request made by the client {father_id}.")

        # Check configuration
        if not configuration:
            configuration = celaut_pb2.Configuration()

        # The offer of the start, if it is valid: its price and its conditions are the
        # ones of this start. A refusal below gives the offer back.
        had_offer = configuration.HasField("offer")
        price = _held_price(held_offer, service, metadata, configuration, service_id)
        # What this node gives to the client, read one time: a peer with a stricter
        # condition does not run the service (#979).
        client_terms = terms.client_terms(held_offer.conditions, held_offer.promises)

        # The operator's hours (`activity_window`). Before anything is charged or built:
        # outside the window this node takes no new work at all. A start with a valid
        # offer has the hours of that offer, not the ones of now (but see
        # `FORCE_ACTUAL_ON_CLOSE_POLICY`). Work descended from a dev client is
        # exactly what "no new work" does not mean -- `nodo execute`, the core services
        # and `nodo pack` all run under one, and the window is there to stop this
        # machine being rented out after hours, not to lock its owner out of it.
        #
        # A running instance asking for a child is new work too, and is refused with
        # everything else: a node that is closed cannot half-take a workload. That is
        # felt by a service that spawns children on demand, which is the honest cost of
        # closing a node while its instances are still running -- `ON_CLOSE: stop` is
        # the setting for an operator who would rather they were not.
        if held_offer.conditions is None or activity_window.force_actual_on_close_policy():
            closed = None if activity_window.is_open() else activity_window.closed_reason()
        else:
            spans = terms.read_schedule(held_offer.conditions)
            closed = None if terms.is_open_at(spans, time.time()) else terms.closed_reason(spans)
        if closed and not descends_from_dev_client(father_id):
            reason = closed
            log.LOGGER(f"Refusing to launch service {service_id}: {reason}")
            # Counted apart from every other refusal (issue #337): this is the only one
            # the operator can undo by moving an edge on the SCHEDULE page, so it is
            # what makes "these are my hours" answerable as "and this is what they cost
            # me". A refusal for want of memory would have happened at any hour.
            demand_history.record_refusal(because_closed=True)
            raise Exception(f"Unable to launch service {service_id}: {reason}")

        # Did the father say how much it pays? An absent amount and a zero one are the
        # same here (see Configuration.initial_mu).
        initial_mu_requested = configuration.HasField('initial_mu') \
            and int(configuration.initial_mu.n or 0) > 0

        # The configuration of a start on a peer. The offer is for this node only, so that
        # start has the price of now, also for its default balance (#821).
        peer_start_configuration = configuration

        if not initial_mu_requested:
            # The default balance (#636, 9): `deposits.DEFAULT_INITIAL_PERIODS` periods
            # of the resources that it asked for, by the funding sum of the quotes. The
            # balance of the service alone: each child gets its own default in its own
            # StartService. What the father pays is the `cost` of the candidate (the
            # builds) plus this balance (`_client_charge_mu`, #563, #538).
            configuration.initial_mu.CopyFrom(to_amount(
                default_balance_mu(
                    system_resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)).at_init,
                    service_hash=service_id,
                    arch=get_arch_tag(service=service),
                    service=service,
                    scarcity=price[0],
                    bound=price[1],
                )
            ))
            if had_offer:
                peer_start_configuration = celaut_pb2.Configuration()
                peer_start_configuration.CopyFrom(configuration)
                peer_start_configuration.initial_mu.CopyFrom(to_amount(
                    default_balance_mu(
                        system_resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)).at_init,
                        service_hash=service_id,
                        arch=get_arch_tag(service=service),
                        service=service,
                    )
                ))

        # The operator's network policy, before the balancer -- and before the
        # force_execution bypass below, which overrides peer *selection* and not
        # what this node is willing to have reached on its behalf. Enforced here
        # rather than in the local branch because a node that refuses to reach a
        # domain itself and then pays a peer to reach it has not applied a policy,
        # it has outsourced one. The raise carries the report the client reads:
        # being told which pattern refused which tag is the point (#280).
        enforce_network_policy(
            networks=service.network, bibliography=descriptor_file.bibliography_of(service),
            subject=f"service {service_id}" if service_id else "this service",
        )

        # Refuse admission when a clause of the declared descendant workloads
        # (`initial_environment_workload` and `possible_environment_workload`)
        # has no group that fits anywhere -- neither here nor on any known
        # peer -- right now.
        # Ahead of `forced_peer` on purpose: forcing which peer runs *this*
        # instance doesn't change whether its descendants could ever run.
        workload_admission_failure = evaluate_possible_environment_workloads(
            service=service,
            ignore_network=utils.get_network_name(direction=father_ip),
        )
        if workload_admission_failure:
            log.LOGGER(f"Refusing to launch service {service_id}: {workload_admission_failure}")
            raise Exception(
                f"Unable to launch service {service_id}: {workload_admission_failure}"
            )

        # A father that sets `initial_mu` must give enough for the builds of the
        # children of `initial_environment_workload` (#538): the service pays their
        # `child_start` out of its balance. Refused now, the start fails at once and charges nothing,
        # instead of a parent that retries the start of its children in a loop (#628).
        # Without an `initial_mu`, the father pays the `cost` of the quote, which
        # includes them, plus the default balance.
        if initial_mu_requested:
            try:
                funding_arch = get_arch_tag(service=service)
            except Exception:
                funding_arch = None
            underfunded = evaluate_start_funding(
                service=service,
                metadata=metadata,
                initial_mu=_mu(configuration.initial_mu),
                service_hash=service_id,
                arch=funding_arch,
                price=price,
            )
            if underfunded:
                log.LOGGER(f"Refusing to launch service {service_id}: {underfunded}")
                raise Exception(f"Unable to launch service {service_id}: {underfunded}")

        # A `guest` directory is an execution precondition, not an option: if the
        # parent that launched this service does not export the share it asks
        # for, the service cannot run -- here or anywhere. Checked before the
        # balancer and before any MU is spent, and deliberately not inside
        # `_detect_local_preflight_failure`, which reports a *local* failure worth
        # trying another candidate for. There is no other candidate: the export is
        # materialized from the parent's own rootfs, on the parent's own node.
        #
        # A network share (#268) needs no exporter, but it is held on one node: a
        # member placed anywhere else would get an empty directory under the same
        # id. So the node that holds it is found here, before the balancer, and the
        # member runs there. When no node holds it yet, placement is free.
        try:
            authorize_shares(service=service, father_id=father_id, config=configuration)
            network_shares = authorize_network_shares(
                service=service, father_id=father_id, config=configuration
            )
            share_nodes = locate_network_shares(
                network_shares, ignore_network=utils.get_network_name(direction=father_ip)
            )
        except (ShareAuthorizationError, ShareLocationConflict) as e:
            log.LOGGER(f"Refusing to launch service {service_id}: {e}")
            raise Exception(f"Unable to launch service {service_id}: {e}") from e
        if share_nodes:
            log.LOGGER(
                f"Service {service_id} is a member of a network share held on "
                f"{', '.join(share_nodes)}; restricting execution to them."
            )

        # Every share is served by a virtiofsd on this host, so check it here too,
        # before anything is charged or built (#478). A service with a `guest`
        # directory can only run here, so a missing daemon ends the launch. A service
        # that only exports can still run on a peer: this node stops being a
        # candidate, and the reason goes into the failure message if no peer takes it.
        local_virtiofsd_failure = None
        share_declarations = declarations_for_service(service)
        try:
            check_disk_descriptor(service)
        except ValueError as e:
            log.LOGGER(f"Refusing to launch service {service_id}: {e}")
            raise Exception(f"Unable to launch service {service_id}: {e}") from e
        if share_declarations:
            try:
                virtiofsd.require_usable()
                share_images.require_mountable(
                    str(shared_fs_base_dir(vm_paths.cache_root())))
            except virtiofsd.VirtiofsdUnavailable as e:
                if any(d.guest for d in share_declarations) or share_nodes == [LOCAL]:
                    log.LOGGER(f"Refusing to launch service {service_id}: {e}")
                    raise Exception(f"Unable to launch service {service_id}: {e}") from e
                log.LOGGER(f"Service {service_id} cannot run on this node: {e}")
                local_virtiofsd_failure = str(e)

        # Hidden mode (routing.HIDDEN): this node does not run a service whose traffic
        # would leave the host directly, because that traffic shows its IP address. It is
        # a reason not to run it *here*, not a refusal of the domain: a peer that is not
        # hidden can run it, and this node calls that peer through Tor. So the local
        # candidate is skipped, as for a missing virtiofsd, and the balancer goes on.
        local_hidden_failure = None
        hidden_rejection = hidden_mode_rejection(
            networks=service.network, bibliography=descriptor_file.bibliography_of(service),
            subject=f"service {service_id}" if service_id else "this service",
        )
        if hidden_rejection is not None:
            local_hidden_failure = (
                f"hidden mode does not run '{hidden_rejection.tag}' on this node: "
                f"{hidden_rejection.reason}"
            )
            log.LOGGER(f"Service {service_id} cannot run on this node: {local_hidden_failure}")
        else:
            # The services' egress goes through Tor, and Tor is not up yet: a guest
            # started now would get no egress at all, so a peer runs it instead.
            local_hidden_failure = tor_egress_unready_reason(service.network, descriptor_file.bibliography_of(service))
            if local_hidden_failure:
                log.LOGGER(f"Service {service_id} cannot run on this node now: {local_hidden_failure}")

        # A service that this node keeps without its filesystem cannot run here: the
        # local candidate is skipped, as for a missing virtiofsd, and a peer that holds
        # the service in full can run it. The delegation sends hashes only.
        local_partial_failure = None
        if is_partial(service_id):
            local_partial_failure = (
                f"the service {service_id} is partial on this node: its filesystem is "
                f"not stored, so it cannot run here"
            )
            log.LOGGER(f"Service {service_id} cannot run on this node: {local_partial_failure}")

        # firewalld with the iptables backend (#941): this node starts no instance. A
        # peer still can, so only the local candidate is skipped, before any charge.
        local_firewall_failure = firewalld_refusal()

        # `nodo force_execution` bypass (testing/dev only): the call carries a
        # forced-peer hint correlated via `recursion_guard_token`, never
        # `father_id` -- dev client ids are drawn from a small reusable pool
        # (manager.get_execute_client), so a hint keyed on the client id could
        # leak onto a later, unrelated `execute` call that draws the same
        # recycled id. Popped (consumed) here so it can only ever apply to this
        # one launch. No fallback to the balancer if this fails: forced means
        # forced.
        forced_peer = sc.pop_forced_execution_peer(recursion_guard_token) if recursion_guard_token else None
        pin_local = forced_peer == FORCED_LOCAL
        if pin_local and share_nodes and LOCAL not in share_nodes:
            raise Exception(
                f"Unable to launch service {service_id}: it is pinned to the local node, "
                f"but it is a member of a network share held on {', '.join(share_nodes)}."
            )
        if pin_local and local_partial_failure:
            raise Exception(f"Unable to launch service {service_id}: {local_partial_failure}.")
        if pin_local and local_firewall_failure:
            raise Exception(f"Unable to launch service {service_id}: {local_firewall_failure}")
        if pin_local:
            log.LOGGER(f"Service {service_id} is pinned to the local node (no delegation).")
        elif forced_peer:
            return _force_delegate(
                forced_peer=forced_peer,
                service=service,
                service_id=service_id,
                metadata=metadata,
                configuration=peer_start_configuration,
                father_id=father_id,
                father_ip=father_ip,
                recursion_guard_token=recursion_guard_token,
                share_nodes=share_nodes,
                initial_mu_requested=initial_mu_requested,
                outcome=outcome,
                client=client_terms,
            )

        local_preflight_failure = _detect_local_preflight_failure(
            service=service,
            metadata=metadata,
            configuration=configuration,
        )
        launch_failures = []
        store_full = None  # A candidate that failed because a descriptor did not fit (#819).
        local_attempted = False
        kept: Optional[_Charge] = None  # The charge that an earlier candidate left.
        not_ours = False  # A failure that is not known to be the node's left the charge.

        # A service that inherits any directory from its parent (a `guest=true`
        # xattr) must run on the same node as that parent, because the shared
        # filesystem is materialized locally from the parent's export. The parent
        # launching the child is the authorization; there is no cross-node attach.
        require_parent_colocation = service_requires_parent_colocation(service)
        if require_parent_colocation:
            # Co-location wins over `network.EXECUTE_LOCALLY: false`, and is not a
            # loophole in it. The shared filesystem is materialized locally from the
            # parent's own export: there is no cross-node attach, so "run it on a peer"
            # is not a thing this service can do, and the balancer will offer no local
            # candidate for it to be run as. The launch fails below with the
            # co-location message rather than silently running here -- which is the
            # honest outcome, since what was asked for is impossible rather than
            # merely disallowed.
            log.LOGGER(
                f"Service {service_id} inherits a shared filesystem from its parent "
                f"{father_id}; pinning execution to the local node (no delegation)."
            )

        # One price of this node for the whole launch (#577): the balancer keeps the peers
        # that it covers, and a father whose service a peer runs pays it.
        own_children_mu = 0 if pin_local or require_parent_colocation \
            else _own_children_mu(service)
        own = None if pin_local or require_parent_colocation \
            else _own_price(service, metadata, configuration, own_children_mu)
        for peer, estimated_cost in execution_balancer(
                resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
                service_id=service_id,
                metadata=metadata,
                ignore_network=utils.get_network_name(direction=father_ip),
                configuration=configuration,
                recursion_guard_token=recursion_guard_token,
                arch=get_arch_tag(service=service),
                service=service,
                own=own,
                price=price,
                conditions=held_offer.conditions,
                client=client_terms,
        ):
            charge = None  # The charge that this candidate takes, with no earlier one.
            kept_mu = kept.amount_mu if kept is not None else None
            guest_ran = False  # A guest of this candidate runs, or possibly ran.
            asked = False  # This candidate was asked to start the service.
            own_returned = False  # It said to give the charge back.

            def on_guest() -> None:
                nonlocal guest_ran
                guest_ran = True

            try:
                if require_parent_colocation and peer != 'local':
                    log.LOGGER(
                        f"Skipping peer {short_key(peer)}: service must be co-located with its parent."
                    )
                    continue
                if pin_local and peer != 'local':
                    log.LOGGER(f"Skipping peer {short_key(peer)}: this launch is pinned to the local node.")
                    continue
                if share_nodes and peer not in share_nodes:
                    log.LOGGER(
                        f"Skipping peer {short_key(peer)}: the network share is held on {', '.join(share_nodes)}."
                    )
                    continue
                if peer == 'local' and (
                        local_virtiofsd_failure or local_hidden_failure or local_partial_failure
                        or local_firewall_failure):
                    # Every reason, not the first: a node without virtiofsd that is
                    # also hidden has two, and the operator must fix both.
                    for failure in (local_virtiofsd_failure, local_hidden_failure,
                                    local_partial_failure, local_firewall_failure):
                        if failure:
                            launch_failures.append(f"local: {failure}")
                    continue

                # What the father pays: its `initial_mu`, and only that (#563). The build
                # is taken out of it. The father pays what this node advertises, whoever
                # runs the service (#577).
                initial_mu = _client_charge_mu(
                    peer, estimated_cost,
                    configuration if peer == 'local' else peer_start_configuration,
                    requested=initial_mu_requested, own=own,
                )

                # An amount that does not fund the build and one maintenance period
                # charges nothing: the next candidate may need less.
                funding_failure_of = partial(
                    _funding_failure,
                    peer=peer,
                    configuration=configuration,
                    initial_mu=initial_mu,
                    service=service,
                    metadata=metadata,
                    service_id=service_id,
                    arch=get_arch_tag(service=service),
                    own=own,
                    own_children_mu=own_children_mu,
                    price=price,
                )
                funding_failure = funding_failure_of(estimated_cost=estimated_cost)
                peer_offer, send_offer = None, False
                if peer != 'local' and not funding_failure:
                    # The offer that goes with the start: no other launch sends it (#821).
                    claimed = _claim_offer(
                        peer, estimated_cost, service, metadata, configuration, client_terms)
                    if claimed[0] is not estimated_cost:
                        # The price of a new offer can be different.
                        funding_failure = funding_failure_of(estimated_cost=claimed[0])
                        if not covers(own, claimed[0]):
                            funding_failure = "it costs this node more than it charges"
                    estimated_cost, peer_offer, send_offer = claimed
                if funding_failure:
                    launch_failures.append(f"{peer}: {funding_failure}")
                    continue

                log.LOGGER(f'Service balancer select peer {short_key(peer)}')

                if kept is None:
                    charge = _charge_father(father_id, initial_mu, start_ref, outcome)
                    if charge is None:
                        raise Exception('Launch service error charging ' + father_id)
                    refund_container = charge.refund_container
                else:
                    if initial_mu > kept.amount_mu and not kept.replace(initial_mu):
                        raise Exception('Launch service error charging ' + father_id)
                    # What stays charged is not this candidate's to give back.

                    def keep_the_earlier_charge() -> bool:
                        nonlocal own_returned
                        own_returned = True
                        return True

                    refund_container = [keep_the_earlier_charge]

                # The configuration of this candidate carries what the father paid. The
                # configuration of the launch keeps the balance that the quotes ask for,
                # which the next candidate needs.
                paid_configuration = celaut_pb2.Configuration()
                paid_configuration.CopyFrom(configuration)
                paid_configuration.initial_mu.CopyFrom(to_amount(initial_mu))

                asked = True
                # Delegate the service instance execution.
                if peer != 'local':
                    own_build_mu, peer_build_value = _delegation_terms(
                        estimated_cost, own, own_children_mu)
                    instance = delegate_execution(
                        service_id=service_id,
                        peer=peer,
                        father_id=father_id,
                        metadata=metadata,
                        config=paid_configuration,
                        recursion_guard_token=recursion_guard_token,
                        refund_container=refund_container,
                        # Needed to pick which of our addresses to advertise if the
                        # instance has to be tunnelled through this node.
                        father_ip=father_ip,
                        own_build_mu=own_build_mu,
                        peer_build_mu=peer_build_value,
                        build_paid_mu=_build_paid_to_peer(
                            own_build_mu, peer_build_value, own_children_mu),
                        service=service,
                        # The quote as the peer signed it, in its MU: the tick checks
                        # the maintenance charge of the peer against it (#567).
                        peer_quote=peer_offer,
                        send_offer=send_offer,
                    )

                else:
                    local_attempted = True
                    instance = local_execution(
                        config=paid_configuration,
                        resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
                        father_id=father_id, father_ip=father_ip,
                        metadata=metadata, service=service, service_id=service_id,
                        refund_container=refund_container,
                        # The price that the amount was checked at, and the end of the
                        # hold of the offer: the instance has its price now (#821).
                        price=price, on_instance=held_offer.used,
                        conditions=held_offer.conditions,
                        on_guest=on_guest,
                    )
                on_guest()  # Also for a peer, and for a backend that did not call it.
                if kept is not None:
                    kept.replace(initial_mu)
                movement = (kept or charge).movement
                with stops_instance_on_failure(instance.token):
                    bind_child_token(movement, instance.token, service_id=service_id)

                    #  If the service was from an internal instance, allow it to connect to it's new dependency.
                    #   There is an exception for instances with the "rundev" refix. In such cases there is no container.
                    if "rundev" not in father_id and sc.internal_instance_exists(id=father_id):
                        try:
                            if not allow_connection_to_instance(
                                vmachine_id=father_id,
                                instance=instance.instance,
                                bibliography=descriptor_blocks.read_bibliography(instance),
                            ):
                                log.LOGGER(
                                    f"Firewall allow_connection_to_instance failed for parent instance {father_id}"
                                )
                                # TODO This should be controlled.
                        except Exception as e:
                            log.LOGGER(f"Exception blocking firewall rules to {father_id} for the dependency {service_id}")
                            raise e

                    # Work this node took (issue #337). Here rather than earlier because
                    # this is the first point at which the instance is actually running and
                    # reachable -- counting an admission before that would count attempts.
                    demand_history.record_admission()
                return instance

            except InstanceStillRuns as e:
                # The guest ran or possibly ran: this candidate's charge stays.
                if kept is not None:
                    kept.replace(initial_mu)
                # Another candidate would give this request a second instance.
                log.LOGGER(f"The launch of {service_id} on {short_key(peer)} failed: {e}. No "
                           f"other candidate is tried.")
                raise
            except Exception as e:
               if guest_ran:
                   if kept is not None:
                       kept.replace(initial_mu)
                   # The guest possibly used what the father paid, so the charge stays.
                   log.LOGGER(f"The start of {service_id} on {short_key(peer)} failed after "
                              f"its guest ran: {e}. No other candidate is tried.")
                   raise InstanceStillRuns(e) from e
               if charge is not None:
                   own_returned = charge.given_back
               # A candidate that gives its charge back does not make the start keep it.
               if asked and not own_returned and not node_failure_in(e):
                   not_ours = True
               if kept is not None:
                   kept.replace(kept_mu)  # A dearer candidate gives back the difference.
               elif charge is not None and charge.can_go_back and not charge.given_back:
                   kept = charge
               store_full = full_in(e) or store_full
               log.LOGGER(f"Exception launching service on peer {short_key(peer)}: {str(e)}")
               log.LOGGER(traceback.format_exc())
               launch_failures.append(f"{peer}: {type(e).__name__}: {e}")
               continue

        if local_attempted:
            local_preflight_failure = None

        if require_parent_colocation and not local_attempted:
            launch_failures.append(
                "co-location: service inherits a shared filesystem from its parent "
                "but the local node could not execute it, and delegation is not "
                "allowed for parent-inherited filesystems."
            )

        if share_nodes and not any(
            f.startswith(f"{node}:") for f in launch_failures for node in share_nodes
        ) and not (LOCAL in share_nodes and local_attempted):
            launch_failures.append(
                f"network share: the share is held on {', '.join(share_nodes)}, and the "
                f"balancer did not offer any of those nodes as a candidate."
            )

        if kept is not None and not not_ours and kept.refund():
            log.LOGGER(f"The launch of {service_id} failed on this node's own account: "
                       f"{father_id} gets the charge back.")
            if outcome is not None:
                outcome.gave_back()

        _err_msg = _format_launch_failure(
            service_id=service_id,
            launch_failures=launch_failures,
            local_preflight_failure=local_preflight_failure,
        )
        log.LOGGER(_err_msg)
        # Demand this node could not meet: every place it could have run was tried and
        # none would. Counted, while the validation failures above are not -- a
        # malformed request is not work anybody could have taken, and folding the two
        # together would make the history read as a capacity problem whenever a client
        # sent a bad message.
        demand_history.record_refusal()
        # The cause gives the status of the call (src/gateway/store_full.py).
        raise Exception(_err_msg) from store_full
