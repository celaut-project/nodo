"""``into_catalog_form`` holds the memory lock while it reads a text of an extra from its
block."""
from unittest.mock import patch

import pytest

from src.utils import descriptor_file, formal_parts, network_domain
from src.utils.registry_errors import ServiceSpecUnavailable
from tests.own_process import in_own_process
from tests.test_service_outline import (  # noqa: F401 (``stored`` is a fixture)
    MB, SIZES, _extra, _network, _peak, _registry, node, stored)

pytestmark = pytest.mark.skipif(
    node.IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {node.IMPORT_ERROR}")

if node.IMPORT_ERROR is None:
    from src.manager import networks, resources
    from src.utils import utils as nodo_utils
    from src.utils.config import ConfigManager


class _Lock:
    """Records each reservation. With ``full``, no memory is free."""

    def __init__(self, full: bool = False):
        self.full, self.taken, self.held, self.calls = full, [], 0, []

    def __call__(self, len, timeout=None):
        self.size = len
        self.calls.append((len, timeout))
        return self

    def __enter__(self):
        if self.full:
            raise TimeoutError("no memory")
        self.taken.append(self.size)
        self.held += self.size

    def __exit__(self, *error):
        self.held -= self.size


def _local_form(service_id):
    spec = nodo_utils.load_service_outline(service_id)
    extras: list = []
    network_domain.local_form(spec.network[0], descriptor_file.bibliography_of(spec), extras)
    return extras


def test_the_read_of_a_text_from_its_block_is_reserved(stored):
    service_id, _ = stored(MB)
    spec = nodo_utils.load_service_outline(service_id)
    lock = _Lock()
    with patch.object(resources, "mem_manager", lock):
        extras: list = []
        network_domain.local_form(
            spec.network[0], descriptor_file.bibliography_of(spec), extras)
    assert _extra(MB) in extras
    assert lock.taken == [2 * MB] and lock.held == 0


def test_a_text_in_memory_has_no_reservation(stored):
    _, service = stored(MB)
    lock = _Lock()
    with patch.object(resources, "mem_manager", lock):
        network_domain.local_form(
            service.network[0], descriptor_file.bibliography_of(service), [])
    assert lock.taken == []


@in_own_process
def test_the_peak_of_the_read_is_in_the_reservation(stored):
    for size in SIZES:
        service_id, _ = stored(size)
        _local_form(service_id)  # The caches of the process are not in the peak.
        # ``tracemalloc`` does not see the memory of the copy that protobuf holds.
        peak = _peak(lambda: _local_form(service_id))
        assert peak < 2 * size + 2 * MB, f"size {size}: peak {peak}, {peak - 2 * size} over twice the size"


def test_no_memory_makes_the_spec_unavailable(stored):
    service_id, _ = stored(MB)
    with patch.object(resources, "mem_manager", _Lock(full=True)), \
            pytest.raises(ServiceSpecUnavailable):
        _local_form(service_id)


def test_a_read_that_fails_releases_the_memory(stored):
    service_id, _ = stored(MB)
    lock = _Lock()
    failure = ServiceSpecUnavailable("the block is gone")
    with patch.object(resources, "mem_manager", lock), \
            patch.object(formal_parts, "text_chunks", side_effect=failure), \
            pytest.raises(ServiceSpecUnavailable):
        _local_form(service_id)
    assert (2 * MB) in [size for size, _ in lock.calls] and lock.held == 0


def test_one_request_waits_for_the_memory_one_time(stored):
    service_id, _ = stored(MB)
    registry = _registry(service_id)
    for name in ("b", "c"):
        registry.instances[name] = registry.instances["a"]
    lock = _Lock()
    load = nodo_utils.load_service_outline

    def load_then_fill(service_hash):
        lock.full = False
        out = load(service_hash)
        lock.full = True
        return out

    wait = ConfigManager().get("builder.WAIT_FOR_UNLOCK_MEMORY")

    def members():
        lock.calls.clear()
        assert networks.local_network_instances(_network(), extras=[]) == []
        # The waits of the loads of the specs are not the ones of this test.
        return [timeout for size, timeout in lock.calls if size == 2 * MB]

    with patch.object(networks, "sc", registry), \
            patch.object(networks, "load_service_outline", load_then_fill), \
            patch.object(resources, "mem_manager", lock):
        assert wait and members() == [wait, 0, 0]
        assert members() == [wait, 0, 0]  # Another request waits again.
        with descriptor_file.one_memory_wait():
            assert members() == [wait, 0, 0]
            assert members() == [0, 0, 0]


def test_no_memory_skips_the_member(stored):
    service_id, _ = stored(MB)

    def members():
        with patch.object(networks, "sc", _registry(service_id)):
            return networks.local_network_instances(_network(), extras=[])

    assert len(members()) == 1
    load = nodo_utils.load_service_outline

    def load_then_fill(service_hash):
        # The memory is free for the load of the spec, and not after it.
        out = load(service_hash)
        full.start()
        return out

    full = patch.object(resources, "mem_manager", _Lock(full=True))
    with patch.object(networks, "load_service_outline", load_then_fill):
        try:
            assert members() == []
        finally:
            full.stop()


def test_the_memory_lock_with_no_wait_takes_only_what_is_free():
    with resources.mem_manager(1, timeout=0):
        pass
    with pytest.raises(TimeoutError):
        resources.mem_manager(1 << 62, timeout=0).__enter__()
