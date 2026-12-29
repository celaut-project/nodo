"""A start, a revive and ``nodo inspect`` read the outline of the stored service: the big texts
stay in their blocks, also the ones of the services of its workloads. Their results are the
ones of the full load.
"""
import os
import shutil
from unittest.mock import patch

import pytest
from bee_rpc import block_builder
from bee_rpc.utils import block_pointer

import tests.test_omit_filesystem as node
from protos import celaut_pb2 as celaut
from src.utils import descriptor_blocks, descriptor_file, partial_service
from tests.own_process import in_own_process
from tests.test_service_outline import MB, SIZES, _extra, _filesystem, _network, _peak, _protocol, _small

pytestmark = pytest.mark.skipif(
    node.IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {node.IMPORT_ERROR}")

if node.IMPORT_ERROR is None:
    from src.commands import inspect_service
    from src.gateway.launcher.local_execution import local_execution
    from src.manager import networks
    from src.utils import architecture_match, config_file, notice, policies, quantities
    from src.utils import service_envs, service_report, shared_filesystems
    from src.utils import utils as nodo_utils
    from src.utils.cost_functions import start_funding, workload_admission
    from src.virtualizers import architecture
    from src.virtualizers.firewall import resolve_slot_transport_protocols
    from src.virtualizers.microvm import rootfs

GIB = 1024 ** 3


def _setting(name: str) -> celaut.Descriptor:
    return descriptor_file.load_message(policies._SETTING_FILES[name])


def _resources(target) -> None:
    guest = node.registry_pb2.Sysresources(mem_limit=GIB, disk_space=GIB)
    quantities.set_container(target, at_init=guest, at_most=guest)


def _workload(clauses, size: int) -> None:
    """A workload whose service has its own bibliography. Its architecture names a document of
    many megabytes, which is a block in the stored service."""
    workload = clauses.add().any_of.add().workloads.add(count=2)
    workload.dependency.hash.add(type=b"\x01" * 32, value=bytes(range(32)))
    dependency = workload.dependency.service
    dependency.container.architecture.CopyFrom(
        descriptor_file.load_message("architectures/linux-amd64.descriptor"))
    _resources(dependency.container.resources)
    dependency.api.slot.add(port=1).protocol.add().protocol.CopyFrom(_protocol(0))
    dependency.bibliography.extend(
        descriptor_file.message_bibliography([dependency], extras=[_extra(size, b"b")]))


def _service(size: int):
    """A service with each part that a start reads, and descriptors that name a text of
    ``size`` bytes, in catalog form; and its filesystem."""
    service = celaut.Service(prose="A service for a test.")
    network = service.network.add()
    network.CopyFrom(_network())
    network.protocol.add().protocol.CopyFrom(_protocol(0))
    slot = service.api.slot.add(port=5432)
    slot.protocol.add().protocol.CopyFrom(_protocol(0))
    slot.protocol.add().protocol.CopyFrom(_small())
    service.container.architecture.CopyFrom(
        descriptor_file.load_message("architectures/linux-amd64.descriptor"))
    _resources(service.container.resources)
    service.container.init.policies.add(value=b"/etc/node.conf").descriptor.CopyFrom(
        _setting(policies.CONFIG_FILE))
    variable = service.container.environment_variables.add(key="DATA", description="d")
    variable.value.CopyFrom(_protocol(0))
    _workload(service.initial_environment_workload, size)
    _workload(service.possible_environment_workload, size)
    return service, _filesystem()


class _Node(node.Fixture):
    def runTest(self):
        pass


@pytest.fixture
def stored(monkeypatch):
    """``stored(size)`` stores ``_service`` as the packer does, and gives its id."""
    fixture = _Node()
    fixture.setUp()
    monkeypatch.setattr(architecture, "_SUPPORTED", {"linux/amd64"}, raising=False)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()

    def store(size: int) -> str:
        service, filesystem = _service(size)
        service.bibliography.extend(descriptor_file.message_bibliography(
            [service, filesystem], extras=[_extra(size)]))
        filesystem_block = bytes.fromhex(
            descriptor_blocks.ensure_block(filesystem.SerializeToString()))
        service.container.filesystem = block_pointer(block_id=filesystem_block).SerializeToString()
        blocks = [filesystem_block]
        assert descriptor_blocks.block_texts(service, blocks)
        _, built = block_builder.build_multiblock(service, blocks)
        built = built.rstrip(os.sep)
        service_id = node.import_module._compute_service_hash(built, fixture.spec)
        partial_service.keep_blocks(built)
        shutil.move(built, fixture.registry + service_id)
        return service_id

    yield store
    fixture.doCleanups()


def _network_shares(spec):
    """The requests of ``LocateShare`` for the network shares of ``spec``."""
    return [
        descriptor_blocks.inline(ref.network_share.to_request()).SerializeToString(
            deterministic=True)
        for ref in (shared_filesystems.network_share_ref(spec, declared)
                    for declared in shared_filesystems.network_dirs(spec))]


def _decisions(spec):
    """What a start and a revive read of ``spec``, with no write of a descriptor."""
    bibliography = descriptor_file.bibliography_of(spec)
    of_dependency = getattr(spec, "dependency_bibliography", descriptor_file.bibliography_of)
    asked = []
    with patch.object(workload_admission, "_workload_group_is_satisfiable",
                      lambda request, ignore: asked.append(
                          request.SerializeToString(deterministic=True)) or True):
        assert workload_admission.evaluate_possible_environment_workloads(spec) is None
    with patch.object(start_funding, "is_built", return_value=False):
        children = start_funding.initial_children_mu(spec, scarcity={})
    return {
        "arch": architecture_match.canonical_of_service(spec),
        "resources": quantities.local_resources(
            spec.container.resources, bibliography).SerializeToString(deterministic=True),
        "slots": [resolve_slot_transport_protocols(slot, bibliography=bibliography)
                  for slot in spec.api.slot],
        "variables": networks.network_variables(spec),
        "shares": shared_filesystems.declarations_for_service(spec),
        "colocation": shared_filesystems.service_requires_parent_colocation(spec),
        "config_file": config_file.path_of(spec),
        "notice": notice.is_declared(spec),
        "gateway": rootfs.service_uses_gateway(spec),
        "envs": [s.to_json() for s in service_envs.env_specs(spec)],
        "children": children,
        "workloads": asked,
        "dependencies": [
            workload_admission.group_request(w, of_dependency).SerializeToString(deterministic=True)
            for clause in spec.possible_environment_workload
            for group in clause.any_of for w in group.workloads],
    }


def _written(spec):
    """What a start and ``nodo inspect`` write from ``spec``."""
    with patch.object(local_execution.sc, "get_internal_instance", return_value=b""):
        definition = local_execution._definition(
            spec, [celaut.Instance.Uri_Slot(internal_port=5432)])
    with patch.object(rootfs, "resolve_network", return_value=[]):
        resolutions = rootfs.build_network_resolution(spec, father_id="", config=None)
    config = celaut.Configuration()
    config.environment_variables.add(key="DATA", value=b"x")
    report = service_report.build_report(
        "id", spec, shares=inspect_service._shares(spec),
        node=inspect_service._node_context(spec))
    return {
        "definition": descriptor_blocks.inline(definition).SerializeToString(deterministic=True),
        "resolutions": [getattr(r, "message", r).SerializeToString(deterministic=True)
                        for r in resolutions],
        "record": local_execution._serialize_envs(config, spec),
        "locate": _network_shares(spec),
        "report": report,
    }


def test_a_start_reads_the_same_from_the_outline_and_from_the_full_load(stored):
    service_id = stored(MB)
    outline = nodo_utils.load_service_outline(service_id)
    full = nodo_utils.load_service_from_disk(service_id)
    for read in (_decisions, _written):
        expected = read(full)
        # Each part has something to compare.
        empty = [name for name, value in expected.items() if value in (None, [], {}, b"", 0)]
        assert not set(empty) - {"colocation", "notice", "gateway"}, empty
        assert read(outline) == expected


def test_the_service_of_a_workload_is_read_with_its_dependency_bibliography(stored):
    service_id = stored(MB)
    outline = nodo_utils.load_service_outline(service_id)
    workload = outline.possible_environment_workload[0].any_of[0].workloads[0]
    right = workload_admission.group_request(workload, outline.dependency_bibliography)
    assert architecture_match.canonical_of(right.architecture) == "linux/amd64"
    # Its own bibliography has marks: it does not give the quantities.
    with pytest.raises(quantities.QuantityError):
        workload_admission.group_request(workload)


def test_a_start_a_revive_and_inspect_do_not_load_the_full_service(stored):
    from src.gateway.iterables import start_service_iterable as starting
    from src.manager import manager

    service_id = stored(MB)
    seen = []

    def stop(**kwargs):
        seen.append(kwargs["service"])
        raise KeyboardInterrupt

    iterable = starting.StartServiceIterable.__new__(starting.StartServiceIterable)
    iterable.service_hash, iterable.configuration, iterable.metadata = service_id, None, None
    iterable.client_id = iterable.recursion_guard_token = iterable.recursion_guard_hops = None
    iterable.context = type("Context", (), {"peer": lambda self: "ipv4:10.0.0.1:1"})()

    with patch.object(nodo_utils, "load_service_from_disk", side_effect=AssertionError("full")):
        with patch.object(starting, "launch_service", stop), \
                patch.object(starting, "CONFIGURATION_REQUIRED", False), \
                pytest.raises(KeyboardInterrupt):
            iterable._launch(None)
        with patch.object(manager, "sc") as sc, \
                patch.object(manager, "kill", lambda **kwargs: stop(service=None)), \
                pytest.raises(KeyboardInterrupt):
            sc.get_service_id_by_container_id.return_value = service_id
            manager._revive_locked("token")
        with patch.object(inspect_service, "get_id", return_value=service_id):
            assert inspect_service.read_report(service_id)["sections"]
            assert inspect_service.read_message(service_id)["bibliography"]["entries"]
    assert isinstance(seen[0], nodo_utils.ServiceOutline)


@in_own_process
def test_the_memory_of_a_start_does_not_grow_with_the_size_of_a_text(stored):
    peaks = []
    for size in SIZES:
        service_id = stored(size)
        read = lambda: _decisions(nodo_utils.load_service_outline(service_id))
        # The first call fills the caches of the contract: it does not load a document either.
        first = _peak(read)
        assert first < 16 * MB, first
        peaks.append(_peak(read))
    assert max(peaks) < 16 * MB and peaks[1] - peaks[0] < 2 * MB, peaks


class TestAnUnreadableTextIsNotNoDisk(node.Fixture):

    def test_the_disk_limit_does_not_hide_the_error(self):
        from src.utils.registry_errors import ServiceSpecUnavailable
        from src.virtualizers.microvm import limits

        with patch.object(limits.quantities, "local_resources",
                          side_effect=ServiceSpecUnavailable("gone", "gone")):
            with self.assertRaises(ServiceSpecUnavailable):
                limits.declared_disk_bytes(celaut.Service())
