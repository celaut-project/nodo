"""The packer writes the bibliography of a dependency service with no text of a block in
memory, and the hashes of a complete dependency are the ones of its bytes with the texts."""
import resource
import shutil

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut
from src.packers.service_json import populate_environment_workloads
from src.utils import descriptor_blocks
from src.utils.verify import get_service_list_of_hashes
from tests.own_process import in_own_process
from tests.test_signed_blocks import MB, _add_document, _status, block_dir  # noqa: F401


def _workloads(dependency: dict) -> list:
    return [{"any_of": [{"workloads": [{"count": 1, "dependency": dependency}]}]}]


# Two levels of dependencies, each complete: a hash over a hash.
INNER = {"service": {"container": {"resources": {"at_init": {"mem_limit": 1}}}},
         "is_completed": True}
OUTER = {"service": {"container": {"resources": {"at_init": {"mem_limit": 2}}},
                     "possible_environment_workload": _workloads(INNER)},
         "is_completed": True}


def _packed(dependency: dict):
    service, nested = celaut.Service(), descriptor_blocks.NestedBlocks()
    populate_environment_workloads(
        service.initial_environment_workload, _workloads(dependency), nested)
    return service.initial_environment_workload[0].any_of[0].workloads[0].dependency, nested


def test_the_dependency_has_the_bytes_and_the_hashes_of_the_texts(block_dir, monkeypatch):
    dependency, nested = _packed(OUTER)
    with monkeypatch.context() as patch:
        patch.setattr(descriptor_blocks, "MIN_BLOCK_TEXT", 1 << 40)  # No block.
        inline, none = _packed(OUTER)

    assert nested.pointers and not none.pointers  # The documents of the resources are blocks.
    assert dependency.service != inline.service
    assert b"".join(nested.expanded(dependency.service)) == inline.service.SerializeToString()
    assert dependency.hash == inline.hash == sorted(
        get_service_list_of_hashes(inline.service.SerializeToString()), key=lambda h: h.type)


@in_own_process
def test_the_peak_memory_does_not_grow_with_the_text(monkeypatch, tmp_path, block_dir):
    """A complete dependency with a text of 256 MB, with a limit of 48 MB of new memory."""
    size = 256 * MB
    _add_document(monkeypatch, size, str(tmp_path / "document"))
    _packed(INNER)  # The caches of the files of the contract are full now.
    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    resource.setrlimit(resource.RLIMIT_DATA, (_status("VmData") + 48 * MB, hard))
    try:
        dependency, nested = _packed(INNER)
        length = sum(map(len, nested.expanded(dependency.service)))
    finally:
        resource.setrlimit(resource.RLIMIT_DATA, (soft, hard))
    assert length > size
