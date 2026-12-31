"""Quantities: the resources and the benchmarks of an instance as ``repeated celaut.Quantity``.

The contract gives a resource or a score as a ``celaut.Quantity``: a ``Descriptor`` and a
value. Two quantities are the same resource only if their formals are equal by structure
(``descriptor_file.equal``); ``tags`` and ``prose`` never decide. The formals are the files in
``contract/descriptors/quantities/``.

Inside the node, a list of quantities is read into the local message
``registry.Sysresources`` (``protos/registry.proto``): the CPU as the kernel enforces it
(``cpu_period`` and ``cpu_quota``), the memory, the disk, and the scores by key. This module
is the one place that converts between the two. The rules, all fail-closed:

* a quantity with an empty ``formal``, or with a ``formal`` that the node does not know, is
  refused (the contract: the node refuses a formal that it does not know);
* a formal of a resource is valid only in a list of resources, and a formal of a benchmark
  only in a list of benchmarks;
* in one list two quantities do not have the same ``formal``;
* an absent value says nothing (it is not 0).

The CPU formal is in thousandths of one core over a period of 100 ms. The node keeps it
as ``cpu_period = 100000`` microseconds and ``cpu_quota = value * 100`` microseconds. A
quota over another period is converted to thousandths of a core and rounded up.
"""
from __future__ import annotations

import math
import os
from typing import Dict, Iterable, List, Optional, Tuple

from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.utils import descriptor_file
from src.utils.formal_parts import parts_of

# The period of the CPU formal, in microseconds (100 ms).
CPU_PERIOD_US = 100_000

_RESOURCE_FILES = {
    "cpu": "quantities/resources/cpu.descriptor",
    "memory": "quantities/resources/memory.descriptor",
    "disk": "quantities/resources/disk.descriptor",
    "disk-with-shares": "quantities/resources/disk-with-shares.descriptor",
    "device-memory": "quantities/resources/device-memory.descriptor",
}
_BENCHMARK_DIR = "quantities/benchmarks"


class QuantityError(ValueError):
    """A list of quantities that the node refuses."""


def _read(rel: str) -> descriptor_file.DescriptorFile:
    return descriptor_file.read(os.path.join(descriptor_file.ROOT, rel))


def _descriptor(d: descriptor_file.DescriptorFile) -> celaut.Descriptor:
    # Catalog form: each reference is an index of ``descriptor_file.files()``.
    return descriptor_file.as_message(d)


_RESOURCES: Dict[str, descriptor_file.DescriptorFile] = {
    name: _read(rel) for name, rel in _RESOURCE_FILES.items()
}
# The local hash of each file (an index of this node, never sent). A quantity is looked up by
# the local hash of its descriptor, in the bibliography of the artifact that holds it.
_HASH_OF: Dict[str, str] = {
    name: descriptor_file.local_hash(_descriptor(d)) for name, d in _RESOURCES.items()}
CPU_FORMAL: str = _HASH_OF["cpu"]
MEMORY_FORMAL: str = _HASH_OF["memory"]
DISK_FORMAL: str = _HASH_OF["disk"]
# The disk of a service with shares: the same resource, with the shares in its total.
DISK_WITH_SHARES_FORMAL: str = _HASH_OF["disk-with-shares"]
_DISK_FORMALS = frozenset({DISK_FORMAL, DISK_WITH_SHARES_FORMAL})
DEVICE_MEMORY_FORMAL: str = _HASH_OF["device-memory"]


def _benchmarks() -> Dict[str, descriptor_file.DescriptorFile]:
    """The benchmark files by the key that the node uses: the tag that ends in ``_per_sec``."""
    found: Dict[str, descriptor_file.DescriptorFile] = {}
    root = os.path.join(descriptor_file.ROOT, _BENCHMARK_DIR)
    for name in sorted(os.listdir(root)):
        if not name.endswith(descriptor_file.SUFFIX):
            continue
        d = _read(os.path.join(_BENCHMARK_DIR, name))
        keys = [t for t in d.tags if t.endswith("_per_sec")]
        if len(keys) != 1:
            raise QuantityError(f"The benchmark {name} has no single key that ends in _per_sec.")
        found[keys[0]] = d
    return found


_BENCHMARKS: Dict[str, descriptor_file.DescriptorFile] = _benchmarks()
# The local hash of the formal of each benchmark, by key.
BENCHMARK_FORMALS: Dict[str, str] = {
    key: descriptor_file.local_hash(_descriptor(d)) for key, d in _BENCHMARKS.items()}
_BENCHMARK_KEY_OF: Dict[str, str] = {formal: key for key, formal in BENCHMARK_FORMALS.items()}

# The resources that the local message holds, by local hash.
_FIELD_OF: Dict[str, str] = {
    MEMORY_FORMAL: "mem_limit",
    DISK_FORMAL: "disk_space",
    DISK_WITH_SHARES_FORMAL: "disk_space",
}


def resource(name: str, value: Optional[int]) -> celaut.Quantity:
    """A quantity of the resource ``name`` (``cpu``, ``memory``, ``disk``, ``device-memory``)."""
    q = celaut.Quantity(descriptor=_descriptor(_RESOURCES[name]))
    if value is not None:
        q.value = int(value)
    return q


def benchmark(key: str, value: Optional[int]) -> celaut.Quantity:
    """A quantity of the benchmark of ``key`` (for example ``int_ops_per_sec``)."""
    if key not in _BENCHMARKS:
        raise QuantityError(f"No formal of a benchmark has the key {key!r}.")
    q = celaut.Quantity(descriptor=_descriptor(_BENCHMARKS[key]))
    if value is not None:
        q.value = int(value)
    return q


def cpu_millis(sysres: registry_pb2.Sysresources) -> Optional[int]:
    """The CPU of ``sysres`` in thousandths of one core, or None if it has no quota."""
    if not sysres.HasField("cpu_quota") or not sysres.cpu_quota:
        return None
    period = sysres.cpu_period if sysres.HasField("cpu_period") and sysres.cpu_period else CPU_PERIOD_US
    return math.ceil(sysres.cpu_quota * 1000 / period)


def cpu_millis_exact(quota: int, period: int = 0) -> Optional[int]:
    """The CPU of a CFS pair in thousandths of one core, or None if it is not a whole
    number of them. ``quota`` 0 is no CPU; ``period`` 0 is the default period."""
    quota, period = int(quota or 0), int(period or 0) or CPU_PERIOD_US
    if quota <= 0:
        return 0
    millis, rest = divmod(quota * 1000, period)
    return millis if rest == 0 else None


def whole_cpu(quota: int, period: int = 0) -> Tuple[int, int]:
    """``(period, quota)`` of a CFS pair held to a whole number of thousandths of a core.

    A pair that already is one is returned as it is. Any other is rounded up to the next
    thousandth, in the period of the CPU formal: that is the only precision that a value of
    ``resources/cpu`` has, and so what a ``maintenance`` movement can say.
    """
    quota, period = int(quota or 0), int(period or 0)
    if cpu_millis_exact(quota, period) is not None:
        return period, quota
    return CPU_PERIOD_US, math.ceil(quota * 1000 / (period or CPU_PERIOD_US)) * (CPU_PERIOD_US // 1000)


def _check_formal(q: celaut.Quantity, where: str, seen: set, bibliography=None) -> str:
    """The local hash of the formal of ``q``. ``bibliography`` is the one of the artifact
    that holds the quantity, or None for catalog form."""
    if not len(parts_of(q.descriptor)):
        raise QuantityError(f"A quantity in {where} has no formal.")
    try:
        formal = descriptor_file.local_hash(q.descriptor, bibliography)
    except ValueError as e:
        raise QuantityError(f"A quantity in {where} has a formal that cannot be read: {e}") from None
    if formal in seen:
        raise QuantityError(f"Two quantities in {where} have the same formal.")
    seen.add(formal)
    return formal


def read_resources(quantities: Iterable[celaut.Quantity], where: str = "the resources",
                   into: Optional[registry_pb2.Sysresources] = None,
                   bibliography=None) -> registry_pb2.Sysresources:
    """The resources of a list of quantities, in the local message.

    Raises :class:`QuantityError` for a formal that is not a known resource. The
    memory of a device is known, but the local message does not hold it: the devices
    are not read here.
    """
    out = into if into is not None else registry_pb2.Sysresources()
    seen: set = set()
    for q in quantities:
        formal = _check_formal(q, where, seen, bibliography)
        if formal in _DISK_FORMALS and len(seen & _DISK_FORMALS) > 1:
            raise QuantityError(f"{where} has the disk and the disk with shares: use one.")
        if formal in _BENCHMARK_KEY_OF:
            raise QuantityError(f"A formal of a benchmark is not valid in {where}.")
        if formal == CPU_FORMAL:
            if q.HasField("value"):
                out.cpu_period = CPU_PERIOD_US
                out.cpu_quota = q.value * (CPU_PERIOD_US // 1000)
        elif formal in _FIELD_OF:
            if q.HasField("value"):
                setattr(out, _FIELD_OF[formal], q.value)
        elif formal == DEVICE_MEMORY_FORMAL:
            continue
        else:
            raise QuantityError(f"A quantity in {where} has a formal that this node does not know.")
    return out


def read_benchmarks(quantities: Iterable[celaut.Quantity], where: str = "the benchmarks",
                    into: Optional[registry_pb2.Sysresources] = None,
                    bibliography=None) -> registry_pb2.Sysresources:
    """The scores of a list of quantities, in ``benchmark`` of the local message."""
    out = into if into is not None else registry_pb2.Sysresources()
    seen: set = set()
    scores: Dict[str, int] = {}
    for q in quantities:
        formal = _check_formal(q, where, seen, bibliography)
        key = _BENCHMARK_KEY_OF.get(formal)
        if key is None:
            if formal in _RESOURCE_FORMALS:
                raise QuantityError(f"A formal of a resource is not valid in {where}.")
            raise QuantityError(f"A quantity in {where} has a formal that this node does not know.")
        if q.HasField("value"):
            scores[key] = q.value
    for key in sorted(scores):
        out.benchmark.add(key=key, value=scores[key])
    return out


_RESOURCE_FORMALS = frozenset(_HASH_OF.values())


def disk_formals_of(quantities: Iterable[celaut.Quantity], bibliography=None) -> set:
    """Which disk descriptors a list of quantities has: ``disk``, ``disk-with-shares``."""
    found = set()
    for q in quantities:
        if not len(parts_of(q.descriptor)):
            continue
        formal = descriptor_file.local_hash(q.descriptor, bibliography)
        if formal in _DISK_FORMALS:
            found.add("disk" if formal == DISK_FORMAL else "disk-with-shares")
    return found


def has_disk_with_shares(service: celaut.Service) -> bool:
    """Whether the service gives its disk as ``disk-with-shares``. A node refuses a
    service whose descriptor does not agree with its shares
    (``shared_filesystems.check_disk_descriptor``), so this is read with no tree."""
    bibliography = descriptor_file.bibliography_of(service)
    return "disk-with-shares" in disk_formals_of(
        service.container.resources.at_init, bibliography)


def resource_quantities(sysres: registry_pb2.Sysresources,
                        shares: bool = False) -> List[celaut.Quantity]:
    """The resources of the local message as quantities (cpu, memory, disk; set fields only).

    ``shares``: the service has shares that are a part of its disk
    (``shared_filesystems.counts_in_disk``), so the disk takes ``disk-with-shares``."""
    out: List[celaut.Quantity] = []
    millis = cpu_millis(sysres)
    if millis is not None:
        out.append(resource("cpu", millis))
    if sysres.HasField("mem_limit") and sysres.mem_limit:
        out.append(resource("memory", sysres.mem_limit))
    if sysres.HasField("disk_space") and sysres.disk_space:
        out.append(resource("disk-with-shares" if shares else "disk", sysres.disk_space))
    return out


def benchmark_quantities(sysres: registry_pb2.Sysresources) -> List[celaut.Quantity]:
    """The scores of the local message as quantities, sorted by key."""
    scores = {entry.key: entry.value for entry in sysres.benchmark}
    return [benchmark(key, scores[key]) for key in sorted(scores)]


def of_container(resources: celaut.Service.Container.Resources, bibliography=None
                 ) -> Tuple[registry_pb2.Sysresources, registry_pb2.Sysresources]:
    """``(at_init, at_most)`` of a container, in the local message.

    The scores of ``benchmarks`` are in ``at_init.benchmark``: the minimum that the
    service needs. ``at_most`` has no scores.
    """
    at_init = read_resources(resources.at_init, "resources.at_init", bibliography=bibliography)
    read_benchmarks(resources.benchmarks, "resources.benchmarks", into=at_init,
                    bibliography=bibliography)
    at_most = read_resources(resources.at_most, "resources.at_most", bibliography=bibliography)
    return at_init, at_most


def at_init_of(resources: celaut.Service.Container.Resources, bibliography=None) -> registry_pb2.Sysresources:
    return of_container(resources, bibliography)[0]


def at_most_of(resources: celaut.Service.Container.Resources, bibliography=None) -> registry_pb2.Sysresources:
    return of_container(resources, bibliography)[1]


def set_container(resources: celaut.Service.Container.Resources,
                  at_init: Optional[registry_pb2.Sysresources] = None,
                  at_most: Optional[registry_pb2.Sysresources] = None,
                  shares: bool = False) -> None:
    """Write ``at_init`` (with its scores in ``benchmarks``) and ``at_most`` into a container."""
    if at_init is not None:
        del resources.at_init[:]
        resources.at_init.extend(resource_quantities(at_init, shares))
        del resources.benchmarks[:]
        resources.benchmarks.extend(benchmark_quantities(at_init))
    if at_most is not None:
        del resources.at_most[:]
        resources.at_most.extend(resource_quantities(at_most, shares))


def local_resources(resources: celaut.Service.Container.Resources,
                    bibliography=None) -> registry_pb2.Resources:
    """The resources of a container as the local range ``registry.Resources``.

    ``at_init`` is set when the container gives a resource or a score at the start,
    and ``at_most`` when it gives a most. Raises :class:`QuantityError` for a formal
    that is not valid.
    """
    out = registry_pb2.Resources()
    if isinstance(resources, registry_pb2.Resources):
        out.CopyFrom(resources)
        return out
    at_init, at_most = of_container(resources, bibliography)
    if len(resources.at_init) or len(resources.benchmarks):
        out.at_init.CopyFrom(at_init)
    if len(resources.at_most):
        out.at_most.CopyFrom(at_most)
    return out


def container_resources(local: registry_pb2.Resources,
                        shares: bool = False) -> celaut.Service.Container.Resources:
    """The inverse of :func:`local_resources`: the ``Container.Resources`` of the contract."""
    out = celaut.Service.Container.Resources()
    set_container(out,
                  local.at_init if local.HasField("at_init") else None,
                  local.at_most if local.HasField("at_most") else None, shares)
    return out


def announcement_of(entry, bibliography=None) -> registry_pb2.Sysresources:
    """The resources and the scores of an ``ArchitectureResources``, in the local message.
    ``bibliography`` is the one of the artifact that holds it (None: catalog form)."""
    out = read_resources(entry.resources, "ArchitectureResources.resources",
                         bibliography=bibliography)
    read_benchmarks(entry.benchmarks, "ArchitectureResources.benchmarks", into=out,
                    bibliography=bibliography)
    return out


def localize_announcement(entry, bibliography):
    """A copy of an ``ArchitectureResources`` whose quantities and architecture are in catalog form.

    ``bibliography`` is the one of the artifact that held it. A quantity with a formal that
    this node does not know keeps no readable formal, so :func:`announcement_of` refuses it
    as it refuses any unknown formal. The copy is for the use of this node. Do not send it.
    """
    known = {descriptor_file.local_hash(q.descriptor): q.descriptor
             for q in [resource(name, None) for name in _RESOURCE_FILES]
             + [benchmark(key, None) for key in _BENCHMARKS]}
    out = type(entry)()
    out.CopyFrom(entry)
    for q in list(out.resources) + list(out.benchmarks):
        descriptor_file.localize(q.descriptor, bibliography, known)
    localize_architecture(out.architecture, bibliography)
    return out


def localize_architecture(architecture, bibliography) -> None:
    """Write ``architecture`` (a ``Descriptor``) in catalog form, in place.

    The node matches an architecture by its formal (``architecture_match``), and the formals
    that it knows are in catalog form. One that it does not know keeps no readable formal, so
    no architecture matches it. An architecture with no formal does not change."""
    if not len(parts_of(architecture)):
        return
    from src.utils import architecture_match

    known = {descriptor_file.local_hash(d): d
             for names in architecture_match.ANNOUNCED_FORMALS.values()
             for d in map(architecture_match.formal_descriptor, names)}
    descriptor_file.localize(architecture, bibliography, known)


def set_announcement(entry, sysres: registry_pb2.Sysresources) -> None:
    """Write the local message into an ``ArchitectureResources`` (resources and scores)."""
    del entry.resources[:]
    entry.resources.extend(resource_quantities(sysres))
    del entry.benchmarks[:]
    entry.benchmarks.extend(benchmark_quantities(sysres))
