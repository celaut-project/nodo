"""``GetServiceEstimatedCost`` reads the outline of the stored service: the big texts stay in
their blocks. Its answers and its refusals are the ones of the full load. For a corrupted block both
refuse, with a different message.
"""
import os
import shutil
import tracemalloc
from unittest.mock import MagicMock, patch

import pytest
from bee_rpc import block_builder
from bee_rpc.utils import block_pointer

import tests.test_omit_filesystem as node
from protos import celaut_pb2 as celaut
from src.utils.descriptor_blocks import SignedBlocks
from src.utils import descriptor_blocks, descriptor_file, partial_service
from src.utils.registry_errors import ServiceSpecUnavailable
from tests import network_fixtures
from tests.own_process import in_own_process
from tests.reputation_system.test_offchain_reputation import _Signer
from tests.test_hidden_network_policy import override
from tests.test_price_volatility import IDLE
from tests.test_service_outline import MB, SIZES, _big_block, _extra, _protocol, _small

pytestmark = pytest.mark.skipif(
    node.IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {node.IMPORT_ERROR}")

if node.IMPORT_ERROR is None:
    from src.gateway.iterables import estimated_cost_iterable as quote
    from src.utils import architecture_match, network_policy, notice, policies, quantities
    from src.utils import utils as nodo_utils
    from src.utils.cost_functions import delegated_price, execution_cost, signed_offer, start_funding
    from src.utils.singleton import Singleton
    from src.utils.tools.query_cache import QueryCache
    from src.virtualizers import architecture

GIB = 1024 ** 3


def as_read(answer):
    """The answer of a handler, as the caller gets it."""
    return answer.message() if isinstance(answer, SignedBlocks) else answer


def _domain_network(tag: str) -> celaut.Service.Network:
    network = network_fixtures.network(tag)
    network.protocol.add().protocol.CopyFrom(_protocol(0))
    return network


def _service(size: int, *, tag: str = "db", unknown_domain: bool = False,
             notice_value: bytes = None) -> celaut.Service:
    """A service with each part that the quote reads, and descriptors that name a text of
    ``size`` bytes."""
    service = celaut.Service()
    network = service.network.add()
    network.CopyFrom(_domain_network(tag))
    if unknown_domain:
        network.domain.descriptor.CopyFrom(_protocol(0))
    slot = service.api.slot.add(port=5432)
    slot.protocol.add().protocol.CopyFrom(_protocol(0))
    slot.protocol.add().protocol.CopyFrom(_small())
    service.container.architecture.CopyFrom(
        descriptor_file.load_message("architectures/linux-amd64.descriptor"))
    guest = node.registry_pb2.Sysresources(mem_limit=GIB, disk_space=GIB)
    quantities.set_container(service.container.resources, at_init=guest, at_most=guest)
    if notice_value is not None:
        setting = service.container.init.policies.add(value=notice_value)
        setting.descriptor.CopyFrom(descriptor_file.load_message(policies._SETTING_FILES[policies.NOTICE]))
    workload = service.initial_environment_workload.add().any_of.add().workloads.add(count=2)
    workload.dependency.hash.add(type=b"\x01" * 32, value=bytes(range(32)))
    quantities.set_container(workload.dependency.service.container.resources, at_init=guest)
    return service


@pytest.fixture
def stored(monkeypatch):
    """``stored(size, **kwargs)`` stores ``_service`` and gives its id."""
    fixture = node.Fixture("__init__")
    fixture.setUp()
    signer = _Signer()
    signer.__enter__()
    monkeypatch.setattr(architecture, "_SUPPORTED", {"linux/amd64"}, raising=False)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()

    def store(size: int, **kwargs) -> str:
        service = _service(size, **kwargs)
        service.bibliography.extend(
            descriptor_file.message_bibliography([service], extras=[_extra(size)]))
        block = bytes.fromhex(descriptor_blocks.ensure_block(b"\x0a\x03\x0a\x01a"))
        service.container.filesystem = block_pointer(block_id=block).SerializeToString()
        _, built = block_builder.build_multiblock(service, [block])
        built = built.rstrip(os.sep)
        service_id = node.import_module._compute_service_hash(built, fixture.spec)
        partial_service.keep_blocks(built)
        shutil.move(built, fixture.registry + service_id)
        return service_id

    store.blocks = fixture.blocks
    yield store
    signer.__exit__(None, None, None)
    fixture.doCleanups()


def _ask(service_id: str, *, full: bool = False, room: bool = True, delegate: bool = False,
         tor_ready: bool = True, peers: list = None):
    """One ``GetServiceEstimatedCost``. ``full`` gives the quote the full load in place of the
    outline. The result has the bytes of the answer, or the refusal."""
    Singleton._instances.pop(QueryCache, None)
    context = MagicMock()
    context.abort.side_effect = RuntimeError("aborted")
    iterable = quote.GetServiceEstimatedCostIterable.__new__(quote.GetServiceEstimatedCostIterable)
    iterable.configuration = celaut.Configuration()
    iterable.service_hash = service_id
    iterable.metadata = node.registry_pb2.Metadata()
    iterable.metadata.hashtag.hash.add(
        type=node.get_configured_hash_spec().id_bytes, value=bytes.fromhex(service_id))
    iterable.context = context

    def peer_quotes(**kwargs):
        peers.append((kwargs["resources"].SerializeToString(deterministic=True),
                      kwargs["peer_arch"]))
        return {"peer": celaut.EstimatedCost()}

    def get(key, default=None):
        return delegate if key == "network.DELEGATE_EXECUTION" else env_get(key, default)

    env_get = quote.env_manager.get
    load = nodo_utils.load_service_from_disk if full else nodo_utils.read_service_outline
    answer = []
    with patch.object(quote, "read_service_outline", load), \
            patch.object(quote.env_manager, "get", get), \
            patch.object(quote, "executes_locally", return_value=True), \
            patch.object(quote, "is_partial", return_value=False), \
            patch.object(execution_cost, "system_scarcity", return_value=IDLE), \
            patch.object(delegated_price, "system_scarcity", return_value=IDLE), \
            patch.object(quote.activity_window, "is_open", return_value=True), \
            patch.object(quote, "get_resource_availability",
                         return_value={"can_execute": room, "reason": "full"}), \
            patch.object(quote, "delegation_time_budget", return_value=5), \
            patch.object(quote, "peer_round", lambda service_id, configuration, ask: ask()), \
            patch.object(quote, "quotes_from_peers", peer_quotes), \
            patch.object(start_funding, "is_built", return_value=False), \
            patch("src.routing.policy.service_egress_via_tor", return_value=not tor_ready), \
            patch("src.routing.registry.TOR.transparent_proxy", return_value=None), \
            patch.object(quote.BeeClient, "respond",
                         side_effect=lambda message_iterator, indices: iter([as_read(message_iterator)])):
        try:
            for piece in iterable.generate():
                if isinstance(piece, celaut.Signed):
                    content = signed_offer.content(piece)
                    content.ClearField("nonce")  # Random, and
                    content.ClearField("valid_until")  # from the clock.
                    answer.append(content.SerializeToString(deterministic=True))
        except Exception as e:
            trailers = [c.args[0] for c in context.set_trailing_metadata.call_args_list]
            return "refused", type(e).__name__, str(e), trailers
    return "offer", answer


def _both(service_id: str, **kwargs):
    """The result of the quote, which must be the one of the full load."""
    peers = [[], []]
    results = [_ask(service_id, full=full, peers=peers[full], **kwargs) for full in (False, True)]
    assert results[0] == results[1]
    assert peers[0] == peers[1]
    return results[0], peers[0]


def test_the_offer_has_the_bytes_of_the_full_load(stored):
    result, _ = _both(stored(MB))
    assert result[0] == "offer" and result[1]
    content = celaut.EstimatedCost.FromString(result[1][0])
    assert int(content.init_maintenance_cost.n) > 0


def test_the_price_for_a_peer_has_the_bytes_of_the_full_load(stored):
    result, peers = _both(stored(MB), room=False, delegate=True)
    assert result[0] == "offer" and result[1]
    assert peers[0][1] == "linux/amd64"


def test_no_room_gives_the_refusal_of_the_full_load(stored):
    result, _ = _both(stored(MB), room=False)
    assert result[0] == "refused" and "full" in result[2]


def test_the_policy_of_the_operator_gives_the_refusal_of_the_full_load(stored):
    service_id = stored(MB)
    with patch.object(network_policy.NetworkPolicy, "from_config",
                      return_value=network_policy.NetworkPolicy(blacklist=["db"])):
        result, _ = _both(service_id)
    assert result[1] == "NetworkPolicyRejection" and "'db'" in result[2]


def test_an_unknown_domain_gives_the_details_of_the_full_load(stored):
    result, _ = _both(stored(MB, unknown_domain=True))
    assert result[0] == "refused" and result[3], result


def test_hidden_mode_gives_the_refusal_of_the_full_load(stored):
    service_id = stored(MB, tag="example.com")
    with override(routing__HIDDEN=True, routing__tor__SERVICE_EGRESS=False):
        result, _ = _both(service_id)
    assert result[1] == "HiddenModeRejection", result


def test_tor_not_ready_gives_the_refusal_of_the_full_load(stored):
    result, _ = _both(stored(MB, tag="example.com"), tor_ready=False)
    assert result[0] == "refused" and "Tor is not ready" in result[2], result


def test_a_notice_that_the_node_cannot_carry_is_refused(stored):
    result, _ = _both(stored(MB, notice_value=b"x"))
    assert result[1] == notice.UnsupportedNoticeException.__name__, result


@pytest.mark.parametrize("damage", ["missing", "corrupted"])
def test_a_service_with_a_damaged_block_is_refused(damage, stored):
    service_id = stored(MB)
    path = _big_block(stored, MB)
    with open(path, "rb") as f:
        data = f.read()
    os.remove(path)
    if damage == "corrupted":
        with open(path, "wb") as f:
            f.write(bytes([data[0] ^ 1]) + data[1:])
    assert _ask(service_id)[0] == "refused"
    # The full load refuses it also. bee-rpc gives the text of the error for a corrupted block.
    assert _ask(service_id, full=True)[0] == "refused"


def test_the_quote_does_not_load_the_full_service(stored):
    service_id = stored(MB)
    with patch.object(nodo_utils, "load_service_from_disk", side_effect=AssertionError("full")):
        assert _ask(service_id)[0] == "offer"
        assert _ask(service_id, room=False, delegate=True, peers=[])[0] == "offer"


def test_an_architecture_that_cannot_be_read_now_is_not_an_unknown_one():
    declared = descriptor_file.load_message("architectures/linux-amd64.descriptor")
    with patch.object(descriptor_file, "equal", side_effect=ServiceSpecUnavailable("block")):
        with pytest.raises(ServiceSpecUnavailable):
            architecture_match.canonical_of(declared, None)


def _peaks(stored, **kwargs):
    """The peak of the memory that a quote allocates, for each size of ``SIZES``."""
    peaks = []
    for size in SIZES:
        service_id = stored(size)
        assert _ask(service_id, **kwargs)[0] == "offer"  # The caches are not in the peak.
        tracemalloc.start()
        try:
            assert _ask(service_id, **kwargs)[0] == "offer"
            peaks.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    return peaks


@in_own_process
def test_the_memory_of_a_quote_does_not_grow_with_the_size_of_a_text(stored):
    small, big = _peaks(stored)
    assert big - small < 2 * MB, (small, big)
    small, big = _peaks(stored, full=True)  # The measure sees the load of a text.
    assert big - small > 8 * MB, (small, big)
