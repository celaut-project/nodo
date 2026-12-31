from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Dict, Generator, List, Optional

import grpc

import protos.celaut_pb2 as celaut
from protos import celaut_pb2
from protos import registry_pb2
from src.balancers.estimated_cost_sorter.estimated_cost_sorter import estimated_cost_sorter
from src.utils import activity_window, terms
from src.utils.bee_client import BeeClient
from src.virtualizers.architecture import UnsupportedArchitectureException
from src.manager.manager import get_client_id_on_other_peer
from src.utils import logger as log
from src.utils.architecture_match import canonical_of_service
from src.utils.cost_functions.architecture_resources import ask_of, should_skip_peer
from src.utils.cost_functions import peer_quotes
from src.utils.cost_functions.delegated_price import covers, delegating_price, own_price
from src.utils.cost_functions.generate_estimated_cost import generate_estimated_cost
from src.identity.grpc_transport import peer_channel
from src.utils.tools.query_cache import HIT, QueryCache, canonical_key, peer_quote_ttl, with_sorted_hashes
from src.utils.tools.recursion_guard import Registry
from src.utils.utils import service_extended, peers_id_iterator
from src.utils.config import ConfigManager
from src.payment_system.mu_conversion import (
    configuration_for_peer,
    estimated_cost_for_local,
    matching_payment_system,
)
from src.utils.short_key import short_key

env_manager = ConfigManager()

SEND_ONLY_HASHES_ASKING_COST = env_manager.get("SEND_ONLY_HASHES_ASKING_COST")
EXTERNAL_COST_TIMEOUT = env_manager.get("EXTERNAL_COST_TIMEOUT")
START_SERVICE_ON_PEER_TIMEOUT = env_manager.get("START_SERVICE_ON_PEER_TIMEOUT")


def _timeout_for_cost_request() -> Optional[int]:
    """Use the cheap estimate timeout only when the request is hash-only."""
    timeout = EXTERNAL_COST_TIMEOUT if SEND_ONLY_HASHES_ASKING_COST else START_SERVICE_ON_PEER_TIMEOUT
    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        return None
    return timeout if timeout > 0 else None


def _shorter(configured: Optional[float], budget: Optional[float]) -> Optional[float]:
    """The shorter of two timeouts, where None means "no limit"."""
    if budget is None:
        return configured
    if configured is None:
        return budget
    return min(configured, budget)


def _log_cost_request_exception(peer_id: str, exc: Exception) -> None:
    if isinstance(exc, grpc.RpcError):
        code = exc.code()
        if code == grpc.StatusCode.DEADLINE_EXCEEDED:
            log.LOGGER(f"Timeout taking the cost for {short_key(peer_id)}: {exc}")
            return
        if code == grpc.StatusCode.UNAVAILABLE:
            log.LOGGER(f"Peer {short_key(peer_id)} is unavailable while taking the cost: {exc}")
            return
    log.LOGGER(f"Exception taking the cost for {short_key(peer_id)}: {exc} (maybe it doesn't have the service)")

def __pretty_format_peers(peers: dict[str, celaut_pb2.EstimatedCost]) -> str:
    
    # Formats an EstimatedCost proto directly, no JSON or extra fields.
    def format_estimated_cost_simple(cost_proto) -> str:
        if not hasattr(cost_proto, 'cost') or \
            not hasattr(cost_proto.cost, 'n') or \
            not hasattr(cost_proto, 'init_maintenance_cost') or \
            not hasattr(cost_proto.init_maintenance_cost, 'n') or \
            not hasattr(cost_proto, 'max_maintenance_cost') or \
            not hasattr(cost_proto.max_maintenance_cost, 'n') or \
            not hasattr(cost_proto, 'maintenance_seconds_loop') or \
            not hasattr(cost_proto, "promises"):
            log.LOGGER(f"Estimated cost is missing required fields, skipping. Estimated cost: {cost_proto}")
            return "Invalid EstimatedCost (missing required fields)"

        fields = []
        if hasattr(cost_proto, 'cost') and hasattr(cost_proto.cost, 'n'):
            fields.append(f"cost: {cost_proto.cost.n}")
        if hasattr(cost_proto, 'init_maintenance_cost') and hasattr(cost_proto.init_maintenance_cost, 'n'):
            fields.append(f"init_maintenance_cost: {cost_proto.init_maintenance_cost.n}")
        if hasattr(cost_proto, 'max_maintenance_cost') and hasattr(cost_proto.max_maintenance_cost, 'n'):
            fields.append(f"max_maintenance_cost: {cost_proto.max_maintenance_cost.n}")
        fields += [
            f"maintenance_seconds_loop: {cost_proto.maintenance_seconds_loop}",
        ]
        from src.utils.cost_functions import price_bound
        bound = price_bound.of_quote(cost_proto)
        fields.append(f"price_bounded: {bound is not None}")
        if bound is not None:
            fields += [
                f"price_volatility: {bound.volatility}",
                f"volatility_period_seconds: {bound.period_seconds}",
            ]
        return "\n" + "\n".join(f"    {line}" for line in fields)
    
    lines = ["Collected execution costs:"]
    lines += [f"- Peer {peer_id}:{format_estimated_cost_simple(cost_proto)}" for peer_id, cost_proto in peers.items()]
    return "\n".join(lines)

def estimate_cost_on_peer(
        peer_id: str,
        resources: registry_pb2.Resources,
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
        timeout: Optional[float] = None,
        new_offer: bool = False,
) -> Optional[celaut_pb2.EstimatedCost]:
    """Ask exactly one peer for its `GetServiceEstimatedCost` on this service.

    ``timeout`` (seconds) shortens the wait below ``EXTERNAL_COST_TIMEOUT``: the time
    that is left for the answer when this node itself must answer by a deadline (#551).

    The configuration is converted to the target peer's MU before asking for a
    quote, and the returned quote is converted back to local MU.  This leaves
    the balancer and the caller with one comparable/accountable scale. The quote as
    the peer sent it, in its MU, is kept in ``peer_quotes``: a delegated row stores it,
    and the maintenance charge of the peer is checked against it (#567).

    A quote already obtained for this very question is reused for
    `network.QUERY_CACHE_PEER_TTL_SECONDS` (#456), so launches that price the same service
    do not ask the same peer again. The question carries no recursion token: what the
    peer remembers is keyed by content (`src/utils/tools/query_cache.py`). A peer that
    delegates can ask its own peers, within the deadline this call gives it (#551).

    The peer keeps the price of an offer for one start only, so a remembered quote compares
    prices for many launches and goes with the start of one (``peer_quotes.claim``). With
    ``new_offer``, the peer is always asked, and its answer is not remembered for other
    launches: the offer is for the launch that asks (#821).
    """
    try:
        payment_system = matching_payment_system(peer_id)
        peer_configuration = configuration_for_peer(
            configuration, payment_system=payment_system
        )
        # The offer that the caller accepted is an offer of this node, not of the peer.
        peer_configuration.ClearField("offer")
        # Shorter than the peer's own quote TTL: it may have served this from its cache.
        ttl = peer_quote_ttl()
        key = canonical_key(
            "peer-quote", peer_id, peer_configuration, with_sorted_hashes(metadata)
        ) if ttl > 0 and not new_offer else None
        if key is not None:
            status, remembered = QueryCache().recall(key)
            if status == HIT:
                local, signed = remembered
                reused = type(local)()
                reused.CopyFrom(local)
                peer_quotes.remember(peer_id, reused, signed)
                return reused
        peer_cost = BeeClient.get_service_estimated_cost(
            peer_channel(peer_id),
            service_extended(
                config=peer_configuration,  # MUlocal -> MUpeer
                metadata=metadata,
                send_only_hashes=SEND_ONLY_HASHES_ASKING_COST,
                client_id=get_client_id_on_other_peer(peer_id=peer_id),
            ),
            timeout=_shorter(_timeout_for_cost_request(), timeout),
            block_skip=not SEND_ONLY_HASHES_ASKING_COST,
        )
        # The offer of the peer is a Signed EstimatedCost of that peer. An offer that the
        # peer did not sign is not an offer.
        from src.utils.cost_functions import signed_offer
        opened = signed_offer.verify(peer_cost, peer_id)
        if opened is None:
            log.LOGGER(f"The offer of {short_key(peer_id)} is not a Signed EstimatedCost of that peer.")
            return None
        cost = estimated_cost_for_local(opened, payment_system=payment_system)  # MUpeer -> MUlocal
        if cost is not None:
            # The quote as the peer sent it, for the check of its maintenance charge (#567).
            peer_quotes.remember(peer_id, cost, peer_cost)
        if key is not None and cost is not None:
            kept = type(cost)()
            kept.CopyFrom(cost)
            signed = type(peer_cost)()
            signed.CopyFrom(peer_cost)
            QueryCache().remember(key, (kept, signed), ttl)
        return cost
    except Exception as e:
        _log_cost_request_exception(peer_id=peer_id, exc=e)
        return None


# How many peers are asked for a price at the same time.
MAX_PARALLEL_QUOTES = 16


def quotes_from_peers(
        resources: registry_pb2.Resources,
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
        peer_arch: Optional[str] = None,
        ignore_network: str = None,
        timeout: Optional[float] = None,
) -> Dict[str, celaut_pb2.EstimatedCost]:
    """The price of each peer that answers, in local MU.

    The peers are asked at the same time, not one after the other. With ``timeout``
    (seconds), only the answers that arrive in that time count: this node has its own
    deadline to keep (#551). Each call also gets ``timeout`` as its gRPC deadline, so a
    peer knows how long it has, and passes a shorter one to its own peers.
    """
    candidates = []
    for peer_id in peers_id_iterator(ignore_network=ignore_network):
        # The peer's own announcement already says it could never take this:
        # it does not run the architecture, or the request exceeds what it
        # announced (#454, #459). A peer that announced nothing is asked.
        if should_skip_peer(peer_id, peer_arch, ask_of(resources), "GetServiceEstimatedCost"):
            continue
        candidates.append(peer_id)
    if not candidates:
        return {}

    log.LOGGER(f"Check cost on peers {', '.join(candidates)}")
    executor = ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_QUOTES, len(candidates)))
    try:
        futures = {
            executor.submit(
                estimate_cost_on_peer,
                peer_id=peer_id, resources=resources, metadata=metadata,
                configuration=configuration, timeout=timeout,
            ): peer_id
            for peer_id in candidates
        }
        done, _ = wait(futures, timeout=timeout)
        quotes = {}
        for future in done:
            try:
                cost = future.result()
            except Exception as e:
                _log_cost_request_exception(peer_id=futures[future], exc=e)
                continue
            if cost is not None:
                quotes[futures[future]] = cost
        return quotes
    finally:
        # Do not wait for a late peer: its call ends at its own gRPC deadline.
        executor.shutdown(wait=False)


def _sorted_at_a_profit(
        costs: Dict[str, celaut_pb2.EstimatedCost],
        own: Optional[celaut_pb2.EstimatedCost],
        initial_mu: Optional[int] = None,
) -> List[tuple[str, celaut_pb2.EstimatedCost]]:
    """``costs`` cheapest first, without the peers that this node would delegate at a loss.

    The client pays what this node advertises, whoever runs the service (#577), so a
    peer is a cost to cover: it is a candidate only if ``own``, the price of this node,
    covers its quote, also at the most that the service may grow to
    (``delegated_price.covers``). The cost yielded is still the quote
    of the peer: the launcher needs it for what the peer takes. Without ``own`` no
    price can be covered, and only the local node is a candidate.
    """
    kept = {}
    for peer, cost in costs.items():
        if peer == 'local' or (own is not None and covers(own, cost)):
            kept[peer] = cost
        else:
            log.LOGGER(f"Peer {short_key(peer)} costs this node more than it charges; not a candidate.")
    return list(estimated_cost_sorter(estimated_costs=kept, initial_mu=initial_mu))


def execution_balancer(
        service_id: str,
        resources: registry_pb2.Resources,
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
        ignore_network: str = None,
        recursion_guard_token: str = None,
        arch: Optional[str] = None,
        service: Optional[celaut.Service] = None,
        own: Optional[celaut_pb2.EstimatedCost] = None,
        price=None,
        conditions=None,
        client: Optional[celaut_pb2.EstimatedCost] = None,
) -> Generator[tuple[str, celaut_pb2.EstimatedCost], None, None]:
    """Every candidate's price for this service, cheapest first.

    ``arch`` is the service's architecture, and only affects the LOCAL quote: it
    selects this node's memory price when the operator prices memory per arch, so the
    figure the balancer compares against its peers is the one this node would
    actually charge. A peer prices the same service by its own policy and answers
    with the result, so nothing has to be told to it.

    ``service`` is the manifest, and is local-only for the same reason: it is read
    to notice a ``read_mode=ro`` declaration, which changes what this node's disk
    floors mean for the quote it offers. A peer applies its own.

    ``own`` is the price of this node for the service when a peer runs it
    (``delegated_price.own_price``): a peer is a candidate only if it covers its quote.
    The launcher gives the price that it then charges, so that both are the same figure.
    Not given, it is priced here. With ``network.EXECUTE_LOCALLY`` off, ``own`` is raised
    in place to the price of a node that only delegates (``delegated_price.delegating_price``,
    #684): the median of the quotes of the peers, when it is higher. The launcher then
    charges that figure.

    ``price`` is the price of the launch (``offer_honor.StartPrice``), and only affects the
    local quote: the candidate ``local`` has the price that the start on this node has, also
    when it is the price of an accepted offer (#821). Not given, it is the price of now.

    ``conditions`` are those of the accepted offer (``HeldOffer.conditions``). The
    instance keeps them, so the candidate ``local`` is ranked with them, not with the
    ones of now (#981). None with no offer, and ``FORCE_ACTUAL_ON_CLOSE_POLICY`` overrides
    them.

    ``client`` has the terms that the client has from this node (``terms.client_terms``). A
    peer with a stricter condition is not a candidate (#979), and its quote does not change
    the price of a node that only delegates. Not given, they are those of ``conditions``.
    """

    # sorted by cost, tuple of celaut.Instances or 'local' and cost
    peers: Dict[str, celaut_pb2.EstimatedCost] = {}
    
    # TODO If there is noting on meta. Need to check the architecture on the buffer and write it on metadata.

    # A node that does not run services itself does not price one. The local quote is
    # not free -- `generate_estimated_cost` resolves the architecture, reads the
    # service's manifest off disk and applies this node's whole pricing policy -- and
    # every bit of it would be spent on a candidate that could never be selected.
    # Skipping it leaves the peers as the only options, so the caller either delegates
    # or fails, which is what network.EXECUTE_LOCALLY: false asks for.
    #
    # The mirror image of DELEGATE_EXECUTION below, and the two are independent: a
    # node with both off has no candidates at all and refuses every launch, which is a
    # coherent thing to ask for (a node that is only a wallet and a peer directory)
    # and not this function's business to second-guess.
    executes_locally = env_manager.get("network.EXECUTE_LOCALLY", True)
    if executes_locally:
        try:
            _local = generate_estimated_cost(
                resources=resources,
                metadata=metadata,
                config=configuration,
                arch=arch,
                service=service,
                **({} if price is None else {"scarcity": price[0], "bound": price[1]}),
            )
            if _local:
                if conditions is not None \
                        and not activity_window.force_actual_on_close_policy():
                    del _local.conditions[:]
                    _local.conditions.extend(conditions)
                peers['local'] = _local
        except UnsupportedArchitectureException as e:
            log.LOGGER(e.__str__())
            pass
        except Exception as e:
            log.LOGGER('Error getting the local cost ' + str(e))
            raise e
    else:
        log.LOGGER('network.EXECUTE_LOCALLY is off; this node prices no work for itself.')

    # A node that will not delegate does not ask anyone for a price: the peer loop is
    # one GetServiceEstimatedCost round-trip per known peer, all of it spent on
    # candidates that could never be selected. Skipping it leaves 'local' as the only
    # option, so the caller either runs the service here or fails -- which is what
    # network.DELEGATE_EXECUTION: false asks for.
    # A request tree that has spent its hops (#456) may still run here, but may not be
    # passed on: a peer selected from here would be handed the StartService with no hops
    # left and refuse it on arrival, so asking for its price is a round-trip each for
    # candidates that could never be selected.
    if env_manager.get("network.DELEGATE_EXECUTION", True) \
            and not Registry().can_forward(recursion_guard_token):
        log.LOGGER(
            f'Request {recursion_guard_token} has no recursion hops left; '
            'only the local node is considered.'
        )
    elif env_manager.get("network.DELEGATE_EXECUTION", True):
        try:
            # The architecture the service needs, read off the service itself rather than
            # `arch` (which is None for one this node cannot run, and that is exactly the
            # service a peer may be asked about).
            peer_arch = canonical_of_service(service) if service else arch
            peers.update(quotes_from_peers(
                resources=resources, metadata=metadata, configuration=configuration,
                peer_arch=peer_arch, ignore_network=ignore_network,
            ))
        except Exception as e:
            log.LOGGER('Error iterating peers on service balancer:' + str(e))
    else:
        log.LOGGER('network.DELEGATE_EXECUTION is off; only the local node is considered.')

    if any(peer != 'local' for peer in peers):
        if client is None:
            client = terms.client_terms(conditions)
        for peer in [peer for peer in peers if peer != 'local']:
            stricter = terms.stricter_than(peers[peer], client)
            if stricter:
                log.LOGGER(f"Peer {short_key(peer)} is not a candidate: {stricter}.")
                del peers[peer]

    if own is None and any(peer != 'local' for peer in peers):
        try:
            own = own_price(
                metadata=metadata, configuration=configuration,
                resources=resources, arch=arch, service=service,
            )
        except Exception as e:
            log.LOGGER(f'Error pricing the service for this node, so no peer is covered: {e}')

    # This node does not run the service, so its own rates have no link to what the
    # work costs: the peers set the price (#684). In place, so that the launcher
    # charges the figure that the peers were compared with.
    if own is not None and not executes_locally:
        quoted = delegating_price(own, [cost for peer, cost in peers.items() if peer != 'local'])
        if quoted != own:
            log.LOGGER('This node only delegates: its price is raised to the median of its peers.')
            own.CopyFrom(quoted)

    try:
        log.LOGGER(f"Collected costs of execution {__pretty_format_peers(peers)}")
        # The balance of the start, in local MU: with it the sorter knows the funded life
        # of each quote (#344). A request with no `initial_mu` gets the default periods.
        initial_mu = int(configuration.initial_mu.n) \
            if configuration.HasField("initial_mu") and configuration.initial_mu.n else None
        return _sorted_at_a_profit(peers, own, initial_mu)
    except Exception as e:
        log.LOGGER('Error during estimated cost sorter on execution balancer:' + str(e))
        raise StopIteration
