import math

from protos import celaut_pb2

from src.commands.closing_display import quote_closing_lines
from src.commands.execute import resolve_service_hash
from src.manager.manager import get_dev_clients
from src.utils.bee_client import BeeClient
from src.utils.config import ConfigManager
from src.identity.grpc_transport import local_channel
from src.utils.cost_functions import price_bound
from src.utils.monetary import format_mu
from src.utils.utils import (
    from_amount,
    read_metadata_from_disk,
    service_extended,
)

env_manager = ConfigManager()

# Balance the throwaway estimation client is given, only to authenticate the request;
# it is never spent, since estimating launches nothing, and never quoted.
ESTIMATION_BALANCE_MU = 10 ** 16
# The runs that `nodo estimate` shows the funding of: cost plus the maintenance sum.
FUNDING_HOURS = (1, 24)


def fetch_quote(service: str, *, announce: bool = True):
    """The quote of this node for ``service`` (a resolved hash), or ``None`` after saying why.

    ``nodo estimate`` shows it and ``nodo force_execution --initial-mu-from-estimate``
    takes the funding it suggests.
    """
    metadata = read_metadata_from_disk(service_hash=service)
    if not metadata:
        print(f"Cannot estimate cost. Metadata for service {service} not found.")
        return None

    # Obtain a dev client to authenticate the request.
    clients = get_dev_clients(amount_mu=ESTIMATION_BALANCE_MU)
    try:
        client_id = next(clients)
    except StopIteration:
        print("There is no dev client available with enough balance.")
        return None

    # No `initial_mu`: it does not change the quote (#636, 9). `cost` is what the start
    # spends, the build and the builds of the initial children of the service (#538),
    # with no balance. The lines of the price bound add the balance for some numbers of
    # periods, and for the default of this node (`deposits.DEFAULT_INITIAL_PERIODS`).
    configuration = celaut_pb2.Configuration()

    channel = local_channel()

    if announce:
        print(f"Estimate {service}")
        print("Querying gateway for estimated cost (uses real-time locked RAM)...")

    try:
        estimated_cost = BeeClient.get_service_estimated_cost(
            channel,
            service_extended(
                metadata=metadata,
                config=configuration,
                send_only_hashes=True,   # service is local, only hash needed
                client_id=client_id,
            ),
            block_skip=False,
        )
    except Exception as e:
        print("Execution feasibility: NO")
        print(f"Reason: gateway error — {str(e)}")
        return None
    finally:
        channel.close()

    if not estimated_cost:
        print("Execution feasibility: NO")
        print("Reason: gateway could not generate a valid estimated cost (insufficient resources or unsupported architecture).")
        return None
    return estimated_cost


def default_periods() -> int:
    return int(env_manager.get("deposits.DEFAULT_INITIAL_PERIODS", 360))


def suggested_initial_mu(estimated_cost, periods=None) -> int:
    """The ``initial_mu`` that this node suggests: the ``cost`` of the quote (the builds)
    plus the funding sum of ``periods`` maintenance periods (the default of this node
    if not given). It is the last line of the price bound of ``nodo estimate``.
    """
    periods = int(periods or default_periods())
    loop_seconds = int(estimated_cost.maintenance_seconds_loop or 0)
    cost_mu = from_amount(estimated_cost.cost)
    if loop_seconds <= 0:
        return cost_mu
    return cost_mu + price_bound.funding_sum_mu(
        from_amount(estimated_cost.init_maintenance_cost), loop_seconds,
        price_bound.of_quote(estimated_cost), periods)


def periods_for_seconds(estimated_cost, seconds: int) -> int:
    """The maintenance periods of the quote that cover ``seconds`` (rounded up, one at least)."""
    loop_seconds = int(estimated_cost.maintenance_seconds_loop or 0)
    if loop_seconds <= 0:
        return 1
    return max(1, math.ceil(int(seconds) / loop_seconds))


def initial_mu_for_seconds(estimated_cost, seconds: int) -> int:
    """The ``initial_mu`` that funds ``seconds`` of life at the quote of this node: its
    ``suggested_initial_mu`` for that many periods. The price bound of the quote is in it,
    so a rise of the price inside the bound is covered.
    """
    return suggested_initial_mu(estimated_cost, periods_for_seconds(estimated_cost, seconds))


def estimate(service: str) -> None:
    service = resolve_service_hash(service)
    if not service:
        print("No service allowed.")
        return

    estimated_cost = fetch_quote(service)
    if estimated_cost is None:
        return

    print("Execution feasibility: YES")
    loop_seconds = estimated_cost.maintenance_seconds_loop or 1
    per_hour = lambda amount: format_mu(int(from_amount(amount) * 3600 / loop_seconds))

    print("Estimated costs:")
    print(f"- Builds (cost, no balance): {format_mu(from_amount(estimated_cost.cost))}")
    print(f"- Maintenance, as started:  {per_hour(estimated_cost.init_maintenance_cost)} per hour")
    print(f"- Maintenance, at its most: {per_hour(estimated_cost.max_maintenance_cost)} per hour")
    print(f"- Charged every:            {estimated_cost.maintenance_seconds_loop} seconds")
    for line in price_bound_lines(
            estimated_cost,
            default_periods=default_periods()):
        print(line)
    for line in quote_closing_lines(estimated_cost):
        print(line)


def _period_text(seconds: int) -> str:
    if seconds <= 0:
        return "for the whole life of the instance"
    if seconds % 3600 == 0:
        return f"per {seconds // 3600} h"
    return f"per {seconds} s"


def price_bound_lines(estimated_cost, hours=FUNDING_HOURS, default_periods=None):
    """The price bound of a quote and what a client sends to fund it (#636).

    The funding is the formula of ``EstimatedCost.cost`` in contract/celaut.proto:
    ``cost`` plus, for each maintenance period ``i`` from 1 to ``N``,
    ``init_maintenance_cost`` times ``(1 + price_volatility)^k(i)``
    (``price_bound.funding_sum_mu``). One line for the ``N`` of each of ``hours``, and
    one for ``default_periods``: what this node funds a start with when it carries no
    ``initial_mu`` (``deposits.DEFAULT_INITIAL_PERIODS``).
    """
    bound = price_bound.of_quote(estimated_cost)
    loop_seconds = int(estimated_cost.maintenance_seconds_loop or 0)
    lines = ["Price bound:"]
    if bound is None:
        lines.append("- Bounded: no. The node promises no limit: the price can rise with its load.")
    else:
        lines.append(
            f"- Bounded: yes. The price rises at most {bound.volatility * 100:g} % "
            f"{_period_text(bound.period_seconds)}, from the launch "
            f"(price_volatility {bound.volatility:g}, volatility_period_seconds {bound.period_seconds})."
        )
    if loop_seconds <= 0:
        return lines
    cost_mu = from_amount(estimated_cost.cost)
    init_mu = from_amount(estimated_cost.init_maintenance_cost)
    note = "" if bound is not None else " (at the price of now; no limit)"
    for h in hours:
        periods = math.ceil(h * 3600 / loop_seconds)
        total = cost_mu + price_bound.funding_sum_mu(init_mu, loop_seconds, bound, periods)
        lines.append(f"- Funding for {h} h (cost + sum of {periods} periods): {format_mu(total)}{note}")
    if default_periods:
        periods = int(default_periods)
        total = cost_mu + price_bound.funding_sum_mu(init_mu, loop_seconds, bound, periods)
        lines.append(f"- Default funding, no initial_mu (cost + sum of {periods} periods): "
                     f"{format_mu(total)}{note}")
    return lines
