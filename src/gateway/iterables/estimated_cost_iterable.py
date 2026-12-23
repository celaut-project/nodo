from src.utils import descriptor_file, quantities
from protos import registry_pb2
from src.utils.utils import read_service_from_disk
from typing import Generator, Optional, Tuple

from protos import celaut_pb2
from protos.gateway_bee import rpc_output
from src.utils.tools.query_cache import QueryCache, canonical_key, quote_ttl, with_sorted_hashes
from src.virtualizers.architecture import UnsupportedArchitectureException, get_arch_tag
from src.gateway.iterables.abstract_input_service_iterable import AbstractInputServiceIterable, BreakIteration
from src.utils.bee_client import BeeClient, Buffer
from src.utils.cost_functions.architecture_resources import NOT_EXECUTING_REASON, executes_locally
from src.utils.cost_functions import offer_honor, signed_offer
from src.utils.cost_functions.generate_estimated_cost import generate_estimated_cost
from src.utils.cost_functions.resource_availability import get_resource_availability
from src.utils import activity_window
from src.gateway import unknown_formal
from src.utils.network_policy import (
    HiddenModeRejection,
    NetworkPolicyRejection,
    enforce_hidden_mode,
    enforce_network_policy,
    tor_egress_unready_reason,
)
from src.balancers.execution_balancer.execution_balancer import quotes_from_peers
from src.utils.architecture_match import canonical_of_service
from src.utils.config import ConfigManager
from src.utils.cost_functions.delegated_quote import (
    delegation_time_budget,
    peer_round,
)
from src.utils.cost_functions.delegated_price import covers, delegating_price, own_price
from src.utils.logger import LOGGER as logger
from src.utils.partial_service import is_partial
from src.utils.utils import get_only_the_ip_from_context


env_manager = ConfigManager()


class GetServiceEstimatedCostIterable(AbstractInputServiceIterable):
    RPC = "GetServiceEstimatedCost"
    
    # https://github.com/celaut-project/nodo/issues/70
    
    # With network.DELEGATE_EXECUTION this call also asks the peers (#551): this node
    # delegates StartService, so it offers a service that only a peer can run, at its own
    # price (#577). It does not suppose that the client knows the same
    # peers. The time the caller gives (its gRPC deadline) limits how long the peers
    # are asked, and each hop gives its own peers less: see
    # `src/utils/cost_functions/delegated_quote.py`.
    #
    # The price depends only on what was asked, so it is remembered by the content of
    # the question (#456) rather than guarded by a token: the same quote asked again
    # within `network.QUERY_CACHE_TTL_SECONDS` is priced from memory, and one asked while
    # it is being computed waits for that answer. Whether there is room for it right now
    # is not remembered: it is checked on every answer, so a full node never serves a
    # remembered "can run" and a node that has freed room never serves a remembered
    # "no". See `src/utils/tools/query_cache.py`.

    cost: Optional[int] = None

    def start(self):
        logger('Request for the cost of a service.')
        return super().start()

    def generate(self) -> Generator[Buffer, None, None]:
        try:

            if not self.configuration:
                self.configuration = celaut_pb2.Configuration()
            # An offer is for a start. It does not change a price, and it is not for the
            # peers that this node asks (#821).
            self.configuration.ClearField("offer")

            if not self.service_hash:
                raise Exception("No service hash provided.")

            # A price is an offer, and a closed node has nothing to offer: quoting
            # while outside `activity_window` only gets the asking peer's balancer
            # to select us and then fail at launch, the same reasoning the network
            # policy below is enforced here for (#280).
            #
            # No dev-client exemption on this path, unlike `launch_service`: this
            # RPC is only ever reached by a peer over the wire, so every request
            # arriving here is outside work by construction. The operator's own
            # launches price themselves in-process through
            # `execution_balancer`/`generate_estimated_cost` and never come past
            # here at all.
            #
            # Before the cache, so a closed node never serves a quote it remembers.
            if not activity_window.is_open():
                raise Exception(activity_window.closed_reason())

            # A node that runs nothing itself and delegates nothing has nothing to offer:
            # refused before the service is read or priced.
            if not executes_locally() and not env_manager.get("network.DELEGATE_EXECUTION", True):
                raise Exception(NOT_EXECUTING_REASON)

            service = read_service_from_disk(service_hash=self.service_hash)
            if not service:
                raise Exception(f"Service {self.service_hash} not on local registry.")
            # The lists of the operator refuse the domain itself, on this node and on
            # any peer it would delegate to (#280). So they are not a reason to ask
            # the peers: they end the quote. Hidden mode is different (see below).
            try:
                enforce_network_policy(networks=service.network, bibliography=descriptor_file.bibliography_of(service), subject=f"service {self.service_hash}")
            except NetworkPolicyRejection as e:
                if e.unknown_formals:
                    unknown_formal.refuse(self.context, str(e), e.unknown_formals)
                raise

            local_price, local_refusal = self._local_offer()
            price = self._best_offer(service, local_price)
            if price is None:
                # No peer offers it either: the client gets the reason of this node.
                raise local_refusal
            # The answer is a Signed EstimatedCost: the offer of this node. The price of
            # this node is kept until a time (#657). The price that a peer runs is not:
            # this node holds no promise of that peer, so its offer keeps no price.
            if price is local_price:
                price = offer_honor.sign(price, self.service_hash)
            else:
                price = signed_offer.seal(price, 0, self.service_hash)
            if price is None:
                raise Exception("This node has no identity key: it cannot sign an offer.")

            yield from BeeClient.respond(
                message_iterator=price,
                indices=rpc_output("GetServiceEstimatedCost")
            )

        except UnsupportedArchitectureException as e:
            raise e

        finally:
            # raise BreakIteration
            yield Buffer(signal=True)

    def _local_offer(self) -> Tuple[Optional[celaut_pb2.EstimatedCost], Optional[Exception]]:
        """The price of running the service here, or None and why it cannot run here.

        A refusal here is not the end of the quote: a peer may still run the service, and
        this node can offer that (``_best_offer``, #551). It is raised only if no peer
        offers anything.
        """
        # A node that runs nothing itself has no room to quote. The price below is
        # the price of running the service HERE, and the room check after it is
        # this machine's: answering would tell the asking peer's balancer that this
        # node can take the work, and `launch_service` would then have no local
        # candidate to run it on. Before the cache, so a node that is not executing
        # prices nothing.
        if not executes_locally():
            return None, Exception(NOT_EXECUTING_REASON)

        # A node that keeps the service without its filesystem cannot run it. It can
        # still offer a peer's price (`_best_offer`).
        if is_partial(self.service_hash):
            return None, Exception(
                f"The service {self.service_hash} is partial on this node: its filesystem is not stored."
            )

        # The question as received: the configuration, and the metadata with its
        # hashes in a fixed order (the parser collects them in a set).
        key = canonical_key(
            "GetServiceEstimatedCost",
            self.service_hash,
            self.configuration,
            with_sorted_hashes(self.metadata),
        )
        try:
            price, resources, arch, networks = QueryCache().get_or_compute(
                key,
                quote_ttl(),
                self._quote,
            )
        except (HiddenModeRejection, UnsupportedArchitectureException) as e:
            # A hidden node runs nothing whose traffic leaves this host directly, and a
            # node does not run an architecture it lacks. A peer can do both.
            return None, e
        # A hidden node whose services' egress goes through Tor does not offer what
        # its launcher would then skip while Tor is not ready: the asking peer's
        # balancer would select this node, pay it, and get the service from a third
        # node. Outside the cache, like the room check below: Tor's state changes, the
        # price does not.
        networks, networks_bibliography = networks
        tor_unready = tor_egress_unready_reason(networks, networks_bibliography)
        if tor_unready:
            return None, Exception(f"This node cannot run the service right now: {tor_unready}.")
        # No room, no offer (#280): the same gate `generate_estimated_cost` applies
        # when it is not split from its price. Checked on every request, outside
        # the cache: the cache keeps the price, never the refusal, so a quote
        # refused for lack of room is offered again as soon as room frees.
        availability = get_resource_availability(resources=resources, arch=arch)
        if not availability["can_execute"]:
            # Handing None to respond() used to fail inside the serializer, so the
            # caller got an UNKNOWN status naming a KeyError rather than the reason.
            return None, Exception(
                "This node cannot run the service right now: "
                f"{availability.get('reason') or 'not enough resources.'}"
            )
        return price, None

    def _best_offer(
            self,
            service: celaut_pb2.Service,
            local_price: Optional[celaut_pb2.EstimatedCost],
    ) -> Optional[celaut_pb2.EstimatedCost]:
        """The offer of this node: always its own price, never the price of a peer (#577).

        This node delegates ``StartService`` (``network.DELEGATE_EXECUTION``), so it can
        offer a service that it has no room for, if a peer runs it at no loss: the price
        of a peer is covered by the price of this node (``delegated_price.covers``). The
        client pays what this node advertises, whoever runs the service. It does not
        suppose that the client knows the same peers. The peers are asked within the time
        the caller gives (``delegation_time_budget``), and only when this node has no room:
        with room, the offer is the local price, and the peers would change nothing.
        A node that does not run services itself (``network.EXECUTE_LOCALLY: false``)
        offers ``delegated_price.delegating_price``: its own price, raised to the median
        of the quotes of its peers (#684).
        """
        if local_price is not None or not env_manager.get("network.DELEGATE_EXECUTION", True):
            return local_price
        budget = delegation_time_budget(getattr(self, "context", None))
        if budget is None:
            return local_price
        # The question as the client asked it: `initial_mu` does not change a quote
        # (#636, 9), so the peers are not given a balance.
        configuration = celaut_pb2.Configuration()
        configuration.CopyFrom(self.configuration)

        peer_arch = canonical_of_service(service)
        quotes = peer_round(
            self.service_hash, configuration,
            ask=lambda: quotes_from_peers(
                resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)), metadata=self.metadata,
                configuration=configuration, peer_arch=peer_arch, timeout=budget,
            ),
        )
        if not quotes:
            # None: this node is already asking its peers this question (it came back
            # through a loop, or two clients asked at once). Empty: no peer answered in
            # time. Either way, the answer of a node that does not delegate.
            return local_price
        try:
            own = own_price(
                metadata=self.metadata, configuration=configuration,
                resources=quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)),
                arch=get_arch_tag(service=service), service=service,
            )
        except Exception as e:
            logger(f"Could not price {self.service_hash} for a peer, so no peer is offered: {e}")
            return None
        # A node that does not run services itself prices from its peers (#684).
        if not executes_locally():
            own = delegating_price(own, quotes.values())
        if any(covers(own, cost) for cost in quotes.values()):
            return own
        return None

    def _quote(self) -> Tuple[
        celaut_pb2.EstimatedCost, registry_pb2.Resources, Optional[str],
        Tuple[celaut_pb2.Service.Network, ...],
    ]:
        """The price, whatever the load, with what `generate` checks the room and Tor for."""
        service = read_service_from_disk(service_hash=self.service_hash)

        if not service:
            raise Exception(f"Service {self.service_hash} not on local registry.")

        # This node does not quote a service it would then refuse to run:
        # a price is an offer, and answering one for a service whose
        # networks the policy rejects only gets the peer's balancer to
        # select us and fail at launch (#280).
        enforce_network_policy(
            networks=service.network, bibliography=descriptor_file.bibliography_of(service),
            subject=f"service {self.service_hash}",
        )
        # A hidden node quotes only what it would run itself, and it runs nothing whose
        # traffic leaves this host directly: that traffic shows its IP address.
        enforce_hidden_mode(
            networks=service.network, bibliography=descriptor_file.bibliography_of(service),
            subject=f"service {self.service_hash}",
        )

        # The service's architecture, which selects the memory price when the
        # operator has set one per arch. Read before the service is dropped:
        # the quote and the charge have to come from the same rate, or this
        # node offers one price and bills another.
        service_arch = get_arch_tag(service=service)

        resources = quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service))
        # Kept for the same reason `service_arch` is read here: disk is
        # priced differently for a `read_mode=ro` service (it holds its
        # image and no writable capacity), and the quote and the charge
        # have to agree. The spec is dropped after the quote instead of
        # before it.
        priced_service = service
        del service

        price = generate_estimated_cost(
            metadata=self.metadata,
            config=self.configuration,
            resources=resources,
            arch=service_arch,
            service=priced_service,
            check_availability=False,
        )
        networks = tuple(celaut_pb2.Service.Network.FromString(network.SerializeToString())
                         for network in priced_service.network)
        # The networks hold references into the bibliography of the service: keep it.
        bibliography = descriptor_file.bibliography_of(priced_service)
        if bibliography is not None:
            bibliography = tuple(celaut_pb2.Descriptor.FromString(entry.SerializeToString())
                                 for entry in bibliography)
        return price, resources, service_arch, (networks, bibliography)

    def final(self):
        logger('End request for the cost of a service.')
        return super().final()
