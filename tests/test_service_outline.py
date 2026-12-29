"""The readers that only compare or match the descriptors of a stored service use
``load_service_outline``: their memory does not grow with the texts that are blocks, and their
results are the ones of the full load.
"""
import hashlib
import os
import shutil
import tracemalloc
from pathlib import Path
from unittest.mock import patch

import pytest
from bee_rpc import block_builder
from bee_rpc.utils import block_pointer

import tests.test_omit_filesystem as node
from protos import celaut_pb2 as celaut
from src.utils import descriptor_blocks, descriptor_file, formal_parts, network_domain, partial_service
from src.utils.formal_parts import parts_of
from src.utils.registry_errors import ServiceSpecUnavailable
from tests import share_policies
from tests.test_local_network_instances import _Registry, _member, _stored

pytestmark = pytest.mark.skipif(
    node.IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {node.IMPORT_ERROR}")

if node.IMPORT_ERROR is None:
    from src.commands import execute, service_envs as envs_command
    from src.core_services import benchmark
    from src.manager import networks, shares
    from src.utils import utils as nodo_utils
    from src.utils.cost_functions import execution_cost
    from src.virtualizers import architecture

MB = 1024 * 1024
# The biggest document of the closure of the architecture of the contract has 27 MB. A full
# load of the big size passes what that document costs.
SIZES = (4 * MB, 64 * MB)


def _extra(size: int, last: bytes = b"a") -> celaut.Descriptor:
    """A descriptor with a big text, which is not a file of the contract."""
    out = celaut.Descriptor()
    out.parts.add().text = hashlib.shake_256(b"%d" % size).digest(size - 1) + last
    return out


def _protocol(extra_index: int) -> celaut.Descriptor:
    """A protocol that names the extra ``extra_index``."""
    out = celaut.Descriptor()
    out.parts.add().text = b"name=pgwire "
    out.parts.add().ref = len(descriptor_file.files()) + extra_index
    return out


def _small() -> celaut.Descriptor:
    out = celaut.Descriptor()
    out.parts.add().text = b"name=pgwire"
    return out


def _network() -> celaut.Service.Network:
    """A network that asks for nothing big: the one of a request."""
    network = celaut.Service.Network(
        domain=network_domain.domain(network_domain.CELAUT_INSTANCES, {"name": "db"}))
    network.protocol.add().protocol.CopyFrom(_small())
    return network


def _filesystem() -> celaut.Service.Container.Filesystem:
    """A directory that the service exports, and two that it shares in its network. In
    catalog form."""
    filesystem = celaut.Service.Container.Filesystem()
    for name, keys in (("out", {"shared": b"true"}),
                       ("one", {"share_network": b"0", "share_tag": b"one"}),
                       ("two", {"share_network": b"0", "share_tag": b"two"})):
        branch = filesystem.branch.add(name=name)
        branch.filesystem.SetInParent()
        share_policies.add_share(branch, keys)
    return filesystem


class _Node(node.Fixture):
    def runTest(self):
        pass


@pytest.fixture
def stored(monkeypatch):
    """``stored(size)`` stores a service whose descriptors name a text of ``size`` bytes, and
    gives its id and the message with the texts inline."""
    fixture = _Node()
    fixture.setUp()
    monkeypatch.setattr(architecture, "_SUPPORTED", {"linux/amd64"}, raising=False)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()

    def store(size: int, architecture: bool = False):
        service = celaut.Service()
        network = service.network.add()
        network.CopyFrom(_network())
        # A setting that the node does not know: it hashes it to know that.
        network.policies.add(value=b"x").descriptor.CopyFrom(_protocol(0))
        slot = service.api.slot.add(port=5432)
        slot.protocol.add().protocol.CopyFrom(_small())
        slot.protocol.add().protocol.CopyFrom(_protocol(0))
        if architecture:
            service.container.architecture.CopyFrom(
                descriptor_file.load_message("architectures/linux-amd64.descriptor"))
        variable = service.container.environment_variables.add(key="DATA", description="d")
        variable.value.CopyFrom(_protocol(0))
        filesystem = _filesystem()
        entries = descriptor_file.message_bibliography(
            [service, filesystem], extras=[_extra(size)])
        service.bibliography.extend(entries)
        block = bytes.fromhex(descriptor_blocks.ensure_block(filesystem.SerializeToString()))
        service.container.filesystem = block_pointer(block_id=block).SerializeToString()
        _, built = block_builder.build_multiblock(service, [block])
        built = built.rstrip(os.sep)
        service_id = node.import_module._compute_service_hash(built, fixture.spec)
        partial_service.keep_blocks(built)
        shutil.move(built, fixture.registry + service_id)
        return service_id, service

    store.blocks = fixture.blocks
    store.registry = fixture.registry
    yield store
    fixture.doCleanups()


def _big_block(stored, size: int) -> str:
    """The path of the block of the big text of ``_extra(size)``."""
    return stored.blocks + hashlib.sha3_256(_extra(size).parts[0].text).hexdigest()


def _registry(service_id: str) -> _Registry:
    instance = celaut.Instance()
    instance.api.slot.add(port=5432)
    registry = _Registry({"a": _member(
        None, _stored((5432, [("10.0.0.1", 1)])), ip="10.1.0.1")})
    registry.get_service_id_by_container_id = lambda id: service_id
    return registry


# Each converted site: ``site(service_id, service, size)`` gives its result.

def _members(service_id, service, size):
    with patch.object(networks, "sc", _registry(service_id)):
        return [(i, m.SerializeToString(deterministic=True))
                for i, m in networks.local_network_instances(_network())]


def _declared(service_id, service, size):
    """``declared_networks_of_caller`` and the checks of ``ResolveNetwork``."""
    with patch.object(networks, "sc", _registry(service_id)):
        declared = networks.declared_networks_of_caller("10.1.0.1")
        fitting = networks.check_network_request(declared, _network())
        return len(declared), len(fitting)


def _ancestors(service_id, service, size):
    with patch.object(networks, "sc", _registry(service_id)):
        return len(networks.filter_networks_with_ancestors([_network()], father_id="a"))


def _exports(service_id, service, size):
    registry = _registry(service_id)
    with patch.object(shares, "sc", registry):
        return [(r.share_id, r.path) for r in shares.parent_exported_shares("a")]


def _build_charge(service_id, service, size):
    prices = type("Prices", (), {"build_mu": 7})
    with patch.object(execution_cost, "is_built", return_value=False), \
            patch.object(execution_cost, "prices", return_value=prices()), \
            patch.object(execution_cost, "get_service_hex_main_hash", return_value=service_id):
        return execution_cost.build_charge_mu(node.registry_pb2.Metadata())


def _architecture(service_id, service, size):
    return benchmark.declared_architecture(service_id)


def _split(service_id, service, size):
    from src.utils import container_filesystem
    seen = []
    with patch.object(container_filesystem, "split_oversized_filesystem_block",
                      lambda outline: seen.append(outline.container.filesystem)):
        node.gateway_utils._split_oversized_filesystem_block(service_id)
    return seen


def _env_command(service_id, service, size):
    seen = []
    with patch.object(envs_command, "resolve_service_hash", return_value=service_id), \
            patch.object(envs_command, "emit_json", seen.append):
        envs_command.service_envs_command(service_id, as_json=True)
    return seen


def _execute_envs(service_id, service, size):
    return execute.complete_envs(service_id, {"DATA": "x"}, interactive=False)


SITES = [_members, _declared, _ancestors, _exports, _build_charge, _architecture, _split,
         _env_command, _execute_envs]


ARCHITECTURE_SITES = (_build_charge, _architecture)


def _full(service_hash):
    """``load_service_outline`` replaced by the full load."""
    return nodo_utils.load_service_from_disk(service_hash)


@pytest.mark.parametrize("site", SITES)
def test_a_site_gives_the_result_of_the_full_load(site, stored):
    service_id, service = stored(MB, architecture=site in ARCHITECTURE_SITES)
    result = site(service_id, service, MB)
    assert result not in (None, [], 0, (0, 0))
    patches = [patch.object(module, "load_service_outline", _full)
               for module in (nodo_utils, networks, shares, envs_command, execute)]
    patches += [patch.object(module, "read_service_outline", _full)
                for module in (nodo_utils, execution_cost)]
    for p in patches:
        p.start()
    try:
        assert site(service_id, service, MB) == result
    finally:
        for p in patches:
            p.stop()


def _peak(action) -> int:
    """The peak of the memory that ``action`` allocates."""
    # A memory reservation logs the state of the machine. For that, psutil keeps the command
    # line of each process: megabytes on a busy machine, which are not memory of ``action``.
    with patch("src.manager.resources._get_nodo_ch_memory_stats", lambda: (0, 0)):
        tracemalloc.start()
        try:
            action()
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()


def _peaks(stored, action, architecture: bool):
    """The peak of the memory that ``action`` allocates, for each size of ``SIZES``."""
    peaks = []
    for size in SIZES:
        service_id, service = stored(size, architecture=architecture)
        action(service_id, service, size)  # The caches of the process are not in the peak.
        peaks.append(_peak(lambda: action(service_id, service, size)))
    return peaks


@pytest.mark.parametrize("architecture", [False, True])
def test_the_measure_sees_a_full_load(architecture, stored):
    small, big = _peaks(stored, lambda service_id, *_: _full(service_id), architecture)
    assert big - small > 8 * MB, (small, big)


@pytest.mark.parametrize("site", SITES)
def test_the_memory_of_a_site_does_not_grow_with_the_size_of_a_text(site, stored):
    small, big = _peaks(stored, site, site in ARCHITECTURE_SITES)
    assert big - small < 2 * MB, (small, big)


@pytest.mark.parametrize("damage", ["missing", "corrupted"])
def test_a_block_that_cannot_be_read_makes_the_spec_unavailable(damage, stored):
    service_id, _ = stored(MB)
    path = _big_block(stored, MB)
    if damage == "missing":
        os.remove(path)
    else:
        data = Path(path).read_bytes()
        os.remove(path)
        Path(path).write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises(ServiceSpecUnavailable):
        nodo_utils.load_service_outline(service_id)
    assert nodo_utils.read_service_outline(service_id) is None


def _removed_after_the_load(stored):
    """``load_service_outline`` for a block that goes away after the load."""
    load = nodo_utils.load_service_outline

    def outline(service_hash):
        out = load(service_hash)
        os.remove(_big_block(stored, MB))
        return out

    return outline


def test_a_block_that_goes_away_after_the_load_skips_the_member(stored):
    service_id, service = stored(MB)
    with patch.object(networks, "load_service_outline", _removed_after_the_load(stored)):
        assert _members(service_id, service, MB) == []


def test_a_block_that_goes_away_after_the_load_stops_the_ancestor_walk(stored):
    service_id, service = stored(MB)
    with patch.object(networks, "load_service_outline", _removed_after_the_load(stored)):
        with pytest.raises(networks.NetworkAuthorizationError):
            _ancestors(service_id, service, MB)


def test_a_text_that_cannot_be_read_grants_no_export(stored):
    service_id, service = stored(MB)
    with patch.object(shares, "exported_refs", side_effect=ServiceSpecUnavailable("block")):
        with pytest.raises(shares.ShareAuthorizationError):
            _exports(service_id, service, MB)


def test_a_request_is_refused_when_a_block_of_its_caller_goes_away(stored):
    service_id, _ = stored(MB)
    request = _network()
    with patch.object(networks, "sc", _registry(service_id)), \
            patch.object(networks, "enforce_network_policy"), \
            patch.object(networks, "enforce_hidden_resolution"), \
            patch.object(networks, "load_service_outline", _removed_after_the_load(stored)):
        bibliography = descriptor_file.message_bibliography([request])
        with pytest.raises(networks.NetworkRequestRejected, match="cannot be read now"):
            networks.resolve_network_for_peer(
                request, caller_ip="10.1.0.1", bibliography=bibliography)


def test_an_entry_that_the_node_keeps_has_the_bytes_of_its_block(stored):
    """The extras of ``into_catalog_form`` have the texts that are not files of the
    contract."""
    service_id, service = stored(MB)
    results = []
    for spec in (nodo_utils.load_service_outline(service_id), service):
        extras: list = []
        copy = network_domain.local_form(
            spec.network[0], descriptor_file.bibliography_of(spec), extras)
        results.append((copy, [
            [(kind, bytes(value) if kind == formal_parts.TEXT else value)
             for kind, value in map(formal_parts.unpack, parts_of(extra))]
            for extra in extras]))
    assert results[0] == results[1]
    assert [("text", _extra(MB).parts[0].text)] in results[0][1]


def test_a_service_with_no_bibliography_has_none(stored):
    service_id, _ = stored(MB)
    outline = nodo_utils.load_service_outline(service_id)
    assert descriptor_file.bibliography_of(outline) is not None
    assert descriptor_file.bibliography_of(outline._replace(bibliography=[])) is None
