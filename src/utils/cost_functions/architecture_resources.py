"""Per-architecture resources a node announces (`Peer.resources`) and the peer pre-filter.

Two halves of one contract (#459, absorbing #454):

* **What this node announces**: one ``ArchitectureResources`` per architecture it can
  boot, whose ``resources`` is the most one instance of that architecture could
  be granted here -- cores, memory and disk as the machine has them, capped by the
  operator's ``host_limits`` -- and this node's measured per-core ``benchmark`` scores for
  that architecture. Ceilings, not headroom: they describe the machine, so the signed
  announcement only changes when the machine, its caps or its scores do, and the
  announcement cache (``gateway.utils._sign_peer``) keeps hitting. A node with
  ``network.EXECUTE_LOCALLY: false`` runs nothing itself, so it announces none: the
  machine it sits on is not on offer, and every peer summing what it could reach
  would otherwise count capacity this node refuses to use.

* **What a node does with a peer's**: before asking a peer ``GetServiceEstimatedCost``
  or ``GetResourceAvailability``, check the last ``Peer`` it announced (kept verbatim in
  ``peer.advertisement``). A peer that announced resources but not the service's
  architecture does not run it; one whose announced ceilings or scores the request does
  not fit could never admit it. Either way the round-trip is skipped. A peer that
  announced nothing is asked as before, and so is any request whose architecture this
  node cannot name.

The pre-filter only ever skips what can never fit. A request within the ceilings can
still be refused for load, and that is what the call is for.
"""
from __future__ import annotations
from datetime import datetime
from typing import Iterable, List, Optional, Sequence, Tuple

from src.utils import quantities
from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.routing.policy import hidden_mode
from src.utils import benchmark, host_limits, keyvalue, logger as log
from src.utils import architecture_match
from src.utils.config import ConfigManager
from src.utils.short_key import short_key
from src.utils.formal_parts import parts_of

CPU_PERIOD_US = host_limits.DEFAULT_CPU_PERIOD_US

env_manager = ConfigManager()


def executes_locally() -> bool:
    """Whether this node runs work itself (``network.EXECUTE_LOCALLY``), or only delegates it."""
    return bool(env_manager.get("network.EXECUTE_LOCALLY", True))


# What a peer is told when it asks this node for room it does not offer: a price, or
# whether an instance fits. One sentence in one place, so the two answers agree.
NOT_EXECUTING_REASON = (
    "This node does not run services itself (network.EXECUTE_LOCALLY is off)."
)


def _cores_bytes_disk() -> Tuple[Optional[float], Optional[int], Optional[int]]:
    """(cores, memory bytes, disk bytes) one instance could be granted, each None if unknown."""
    cores, ram, disk = host_limits.host_totals()
    caps = host_limits.ceilings()
    if caps is not None:
        if caps.cores is not None:
            cores = min(cores, caps.cores) if cores else caps.cores
        if caps.ram_bytes is not None:
            ram = min(ram, caps.ram_bytes) if ram else caps.ram_bytes
        if caps.disk_bytes is not None:
            disk = min(disk, caps.disk_bytes) if disk else caps.disk_bytes
    return cores, ram, disk


def served_architectures() -> List[List[str]]:
    """Alias lists (canonical first) of every architecture this node can boot."""
    from src.utils.architectures import SUPPORTED_ARCHITECTURES

    return [list(aliases) for aliases in SUPPORTED_ARCHITECTURES if aliases]


def architecture_descriptors(aliases: Sequence[str]) -> list:
    """The ``Descriptor`` of each architecture of the contract that a node of ``aliases`` runs
    (``architecture_match.ANNOUNCED_FORMALS``).

    Read once, as REASON 2.5 asks. Empty for an architecture that the contract does not
    describe: the entry then has only its tags, as before.
    """
    return architecture_match.descriptors_of(aliases[0] if aliases else None)


def _two_significant_digits(value: int) -> int:
    """A benchmark score, rounded so it no longer tells one machine from its twin."""
    if value < 100:
        return value
    digits = len(str(value)) - 2
    return round(value, -digits)


def announced_resources(served: Optional[Iterable[Sequence[str]]] = None) -> List[celaut.ArchitectureResources]:
    """This node's ``Peer.resources``: one entry per architecture it serves.

    ``resources`` carries every ceiling that is known -- an unknown one is left unset,
    which a reader takes as "not stated", never as 0 -- and only the benchmark scores
    actually measured: a ``-1`` is absent, so a peer leaves that primitive to the call.

    Empty when this node delegates only (``network.EXECUTE_LOCALLY: false``): its
    ceilings would be capacity no one can get, since the execution balancer never
    offers this node as a candidate. The change reaches known peers on its own --
    ``src/manager/announcement_change.py`` re-sends any changed announcement.
    """
    if not executes_locally():
        return []
    cores, ram, disk = _cores_bytes_disk()
    entries = []
    for aliases in served_architectures() if served is None else served:
        for descriptor in architecture_descriptors(aliases) or [None]:
            entries.append(_entry(aliases, descriptor, cores, ram, disk))
    return entries


def _entry(aliases: Sequence[str], descriptor, cores, ram, disk) -> celaut.ArchitectureResources:
    """The entry of one architecture, with the tags of this node and, if the contract has it, its formal."""
    entry = celaut.ArchitectureResources()
    if descriptor is not None:
        parts_of(entry.architecture).extend(parts_of(descriptor))
    entry.architecture.tags.extend(aliases)
    at_most = registry_pb2.Sysresources()
    if cores:
        at_most.cpu_period = CPU_PERIOD_US
        at_most.cpu_quota = int(cores * CPU_PERIOD_US)
    if ram:
        at_most.mem_limit = int(ram)
    if disk:
        at_most.disk_space = int(disk)
    scores = benchmark.measured(benchmark.node_scores(aliases[0]))
    if hidden_mode():
        scores = {key: _two_significant_digits(value) for key, value in scores.items()}
    keyvalue.from_dict(at_most.benchmark, scores)
    quantities.set_announcement(entry, at_most)
    return entry


def ask_of(resources: registry_pb2.Resources) -> registry_pb2.Sysresources:
    """The shape a service's ``Container.Resources`` asks a node about: one ``Sysresources``.

    The limits are ``at_most`` -- what one instance may grow to, the worst case, so a node
    that supports it supports any smaller start -- and ``benchmark`` is ``at_init``'s,
    the minimum per-core score required. ``at_most.benchmark`` carries no meaning and is
    not carried over. This is what ``ArchitectureResources.resources`` holds in a
    ``GetResourceAvailability`` request.
    """
    ask = registry_pb2.Sysresources()
    if resources.HasField("at_most"):
        ask.CopyFrom(resources.at_most)
        ask.ClearField("benchmark")
    if resources.HasField("at_init"):
        ask.benchmark.extend(resources.at_init.benchmark)
    return ask


def container_resources_of(ask: registry_pb2.Sysresources) -> registry_pb2.Resources:
    """Inverse of :func:`ask_of`: the ``Container.Resources`` admission is written against."""
    resources = registry_pb2.Resources()
    resources.at_most.CopyFrom(ask)
    resources.at_most.ClearField("benchmark")
    if len(ask.benchmark):
        resources.at_init.benchmark.extend(ask.benchmark)
    return resources


def container_of_question(question: celaut.ArchitectureResources) -> celaut.Service.Container:
    """The ``Service.Container`` that ``GetResourceAvailability`` takes, for a question
    written as an ``ArchitectureResources``: its architecture, ``resources`` as
    ``at_most`` and ``benchmarks`` as the minimum scores. :func:`question_of_container`
    gives it back."""
    container = celaut.Service.Container()
    if question.HasField("architecture"):
        container.architecture.CopyFrom(question.architecture)
    if len(question.resources) or len(question.benchmarks):
        container.resources.CopyFrom(quantities.container_resources(
            container_resources_of(quantities.announcement_of(question))))
    return container


def question_of_container(container: celaut.Service.Container,
                          bibliography=None) -> celaut.ArchitectureResources:
    """The question that a ``Service.Container`` asks ``GetResourceAvailability``: its
    architecture and the shape of :func:`ask_of`. Raises ``quantities.QuantityError`` for
    a formal that is not valid.

    ``bibliography`` is the one of the message that holds ``container`` (None: catalog
    form). The question is in catalog form, so it does not depend on the order of the
    bibliography."""
    question = celaut.ArchitectureResources()
    # An absent architecture stays absent: it asks for the native one of the node.
    if container.HasField("architecture"):
        question.architecture.CopyFrom(container.architecture)
        if bibliography is not None:
            quantities.localize_architecture(question.architecture, bibliography)
    if container.HasField("resources"):
        quantities.set_announcement(
            question, ask_of(quantities.local_resources(container.resources, bibliography)))
    return question


def request_misfit(
        announced: Sequence[celaut.ArchitectureResources],
        arch: Optional[str],
        ask: registry_pb2.Sysresources,
) -> Optional[str]:
    """Why a peer that announced ``announced`` could never admit this request, or None.

    None -- "ask it" -- when the peer announced nothing (a node that says nothing is
    called as before) or when the request's architecture is unknown here. Otherwise the
    first reason the request cannot fit: the architecture is not announced at all, or a
    declared limit exceeds the announced ceiling, or a required benchmark is above the
    announced measured score (under the same working-set rule admission applies). A
    ceiling or score the peer did not announce is no reason to skip it.
    """
    if not announced or not arch:
        return None
    entry = next(
        (e for e in announced if architecture_match.canonical_of(e.architecture) == arch), None
    )
    if entry is None:
        tags = sorted({architecture_match.canonical_of(e.architecture) or "?" for e in announced})
        return f"it does not run {arch} (it announced {', '.join(tags)})"

    cap = quantities.announcement_of(entry)
    reasons = []
    for field in ("mem_limit", "disk_space"):
        if cap.HasField(field) and ask.HasField(field) and getattr(ask, field) > getattr(cap, field):
            reasons.append(
                f"{field} {getattr(ask, field)} is above its announced {getattr(cap, field)}"
            )
    asked_cores = host_limits.requested_cores(ask.cpu_quota, ask.cpu_period)
    if cap.HasField("cpu_quota") and asked_cores:
        cap_cores = host_limits.requested_cores(cap.cpu_quota, cap.cpu_period)
        if asked_cores > cap_cores:
            reasons.append(f"{asked_cores:.2f} cores is above its announced {cap_cores:.2f}")
    if len(ask.benchmark):
        found, _ = benchmark.shortfalls(
            keyvalue.to_dict(ask.benchmark),
            keyvalue.to_dict(cap.benchmark),
            where=f"by the peer for {arch}",
        )
        reasons.extend(found)
    return "; ".join(reasons) or None


def schedule_closed_reason(spans: Optional[Sequence[Tuple[int, int]]],
                           now: Optional[datetime] = None) -> Optional[str]:
    """Why ``spans``, the condition ``schedule`` of a peer, says it is closed now, or None.

    ``spans`` is the list of ``(start, end)`` of ``terms.read_schedule``. None -- "ask
    it" -- when the peer gives no schedule (always open), and when a span cannot be read:
    a minute out of 0 to 1439, or a span whose two edges are equal. The schedule is a
    hint and the quote is the authority (#344), so a doubt is never a reason to skip.
    ``now`` is a UTC time, by default now.
    """
    if not spans:
        return None
    moment = now or datetime.utcnow()
    minute = moment.hour * 60 + moment.minute
    for start, end in spans:
        if not (0 <= start <= 1439 and 0 <= end <= 1439) or start == end:
            return None
    for start, end in spans:
        if (start <= minute < end) if start < end else (minute >= start or minute < end):
            return None
    return "its announced schedule says that it is closed now"


def stored_schedule(peer_id: str) -> List[Tuple[int, int]]:
    """The spans of the condition ``schedule`` of the last ``Peer`` stored for ``peer_id``.

    Empty if it gives no schedule, if there is no stored announcement, or if it cannot be
    read."""
    try:
        from src.database.sql_connection import SQLConnection

        from src.utils import terms
        from src.utils.peer_gossip import bibliography_of_advertisement, peer_of_advertisement

        blob = SQLConnection().get_peer_advertisement(peer_id)
        peer = peer_of_advertisement(blob)
        if peer is None:
            return []
        return terms.read_schedule(peer.conditions, bibliography_of_advertisement(blob))
    except Exception:
        return []


def stored_announcement(peer_id: str) -> List[celaut.ArchitectureResources]:
    """The ``resources`` of the last ``Peer`` stored for ``peer_id``; [] if none or unreadable.

    An announcement stored before ``Peer.resources`` existed reads as having none, so
    that peer is called as before.
    """
    try:
        from src.database.sql_connection import SQLConnection

        from src.utils.peer_gossip import bibliography_of_advertisement, peer_of_advertisement

        blob = SQLConnection().get_peer_advertisement(peer_id)
        peer = peer_of_advertisement(blob)
        if peer is None:
            return []
        # Catalog form, so that ``quantities.announcement_of`` reads it with no bibliography.
        bibliography = bibliography_of_advertisement(blob)
        return [quantities.localize_announcement(entry, bibliography) for entry in peer.resources]
    except Exception:
        return []


def should_skip_peer(
        peer_id: str,
        arch: Optional[str],
        ask: registry_pb2.Sysresources,
        rpc: str,
) -> bool:
    """True when ``peer_id``'s own announcement says the ``rpc`` call is pointless. Logs why."""
    reason = request_misfit(stored_announcement(peer_id), arch, ask) \
        or schedule_closed_reason(stored_schedule(peer_id))
    if reason:
        log.LOGGER(f"Skipping {rpc} on peer {short_key(peer_id)}: by its own announcement, {reason}.")
        return True
    return False
