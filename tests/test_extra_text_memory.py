"""A text of an extra stays where it is: in its block, or in the message that has it. The
bytes of a message with such extras are the ones of the message with the texts inline."""
import os

import pytest

from protos import celaut_pb2 as celaut
from src.utils import descriptor_blocks, descriptor_file, formal_parts, network_domain
from src.utils.registry_errors import ServiceSpecUnavailable
from src.utils.shared_filesystems import NetworkShare
from tests.own_process import in_own_process
from tests.test_service_outline import (  # noqa: F401 (``stored`` is a fixture)
    MB, SIZES, _big_block, _extra, _peak, node, stored)

pytestmark = pytest.mark.skipif(
    node.IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {node.IMPORT_ERROR}")

if node.IMPORT_ERROR is None:
    from src.utils import utils as nodo_utils


def _local_form(spec, bibliography=None):
    extras: list = []
    network = network_domain.local_form(
        spec.network[0],
        bibliography or descriptor_file.bibliography_of(spec), extras)
    return network, extras


def _request(network, extras):
    return descriptor_blocks.add_bibliography(
        celaut.NetworkResolutionRequest(network=network), extras)


def _inline_request(service):
    """The bytes of the request with each text in memory."""
    network, extras = _local_form(service)
    extras = [descriptor_file._message(
        (kind, bytes(value) if kind == formal_parts.TEXT else value)
        for kind, value in map(formal_parts.unpack, formal_parts.parts_of(extra)))
        for extra in extras]
    request = celaut.NetworkResolutionRequest(network=network)
    request.bibliography.extend(
        descriptor_file.message_bibliography([request], extras=extras))
    return request.SerializeToString()


def _bytes(message) -> bytes:
    return b"".join(descriptor_blocks.pieces(message))


def test_a_request_with_an_extra_in_a_block_has_the_same_bytes(stored):
    service_id, service = stored(MB)
    spec = nodo_utils.load_service_outline(service_id)
    request = _request(*_local_form(spec))
    assert isinstance(request, descriptor_blocks.BlockedMessage)
    assert _bytes(request) == _inline_request(service)


def test_a_request_with_an_extra_in_memory_has_the_same_bytes(stored):
    _, service = stored(MB)
    network, extras = _local_form(service)
    request = _request(network, extras)
    assert isinstance(request, descriptor_blocks.BlockedMessage)
    assert _bytes(request) == _inline_request(service)


def test_an_extra_stays_readable_after_its_bibliography_is_cleared(stored):
    """A delegated start clears the bibliography of the answer of the peer."""
    _, service = stored(MB)
    expected = _inline_request(service)
    answer = celaut.NetworkResolutionRequest(network=service.network[0])
    answer.bibliography.extend(service.bibliography)
    extras: list = []
    descriptor_file.into_catalog_form(answer, answer.bibliography, extras)
    answer.ClearField("bibliography")
    assert _bytes(_request(answer.network, extras)) == expected


def test_a_share_request_has_the_bytes_of_the_texts_inline(stored):
    service_id, service = stored(MB)
    spec = nodo_utils.load_service_outline(service_id)

    def request(source):
        domain = celaut.Policy()
        domain.descriptor.parts.add().ref = next(
            i for i, entry in enumerate(service.bibliography)
            if len(entry.parts[0].text) == MB)
        return NetworkShare(
            domain=domain, name="n", env="e", env_value=b"v",
            bibliography=descriptor_file.bibliography_of(source)).to_request()

    assert _bytes(request(spec)) == _bytes(request(service))


@in_own_process
def test_the_peak_of_a_request_does_not_grow_with_the_size_of_a_text(stored):
    peaks = []
    for size in SIZES:
        service_id, _ = stored(size)
        spec = nodo_utils.load_service_outline(service_id)

        def action():
            _request(*_local_form(spec))

        action()  # The caches of the process are not in the peak.
        peaks.append(_peak(action))
    assert peaks[1] - peaks[0] < 2 * MB, peaks


def test_a_block_that_goes_away_makes_the_spec_unavailable(stored):
    service_id, _ = stored(MB)
    spec = nodo_utils.load_service_outline(service_id)
    network, extras = _local_form(spec)
    os.remove(_big_block(stored, MB))
    with pytest.raises(ServiceSpecUnavailable):
        _request(network, extras)
