"""An ``EstimatedCost`` for a test, written with the names of the old offer fields.

The contract removed ``price_bounded``, ``price_volatility``, ``volatility_period_seconds``,
``launch_scarcity``, ``closes_at`` and ``on_close`` from ``EstimatedCost``: they are terms
now (``src/utils/terms.py``), the promises ``price-bound`` and ``launch-load`` and the
conditions ``schedule`` and ``on-close``. A test gives the old names here, and gets the
offer of the contract.
"""
import time
from typing import Iterable, Mapping, Optional, Tuple, Union

from protos import celaut_pb2 as celaut
from src.utils import terms

# The values of the enum ``OnClose`` that the old ``EstimatedCost`` had, by their names in
# ``terms/conditions/on-close``.
_ON_CLOSE_NUMBERS = {0: None, 1: "refuse", 2: "hibernate", 3: "stop"}


def on_close_name(value: Union[int, str, None]) -> Optional[str]:
    """The name of an on-close: a name stays, a number of the old enum gives its name."""
    if value is None or isinstance(value, str):
        return value or None
    return _ON_CLOSE_NUMBERS.get(int(value))


def schedule_closing_at(closes_at: int, now: Optional[float] = None) -> celaut.Policy:
    """A condition ``schedule`` whose next close after ``now`` is the minute of
    ``closes_at`` (``terms.next_close``). The span opens at the minute of ``now``."""
    now = time.time() if now is None else now
    start = int(now % 86400) // 60
    end = int(closes_at % 86400) // 60
    if end == start:
        start = (start - 1) % 1440
    return terms.schedule([(start, end)])


def estimated_cost(*, price_bounded: bool = False, price_volatility: float = 0.0,
                   volatility_period_seconds: int = 0,
                   launch_scarcity: Union[Mapping[str, int], Iterable[Tuple[str, int]], None] = None,
                   closes_at: int = 0, on_close: Union[int, str, None] = None,
                   now: Optional[float] = None, **fields) -> celaut.EstimatedCost:
    """``celaut.EstimatedCost(**fields)`` with the old offer fields as its terms."""
    offer = celaut.EstimatedCost(**fields)
    if price_bounded:
        terms.set_term(offer.promises,
                       terms.price_bound(price_volatility, volatility_period_seconds))
    if launch_scarcity:
        pairs = launch_scarcity.items() if isinstance(launch_scarcity, Mapping) \
            else launch_scarcity
        offer.promises.append(terms.launch_load({k: int(v) for k, v in pairs}))
    if closes_at:
        offer.conditions.append(schedule_closing_at(closes_at, now))
    name = on_close_name(on_close)
    if name is not None:
        offer.conditions.append(terms.on_close(name))
    return offer
