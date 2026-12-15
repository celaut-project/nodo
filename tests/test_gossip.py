"""Gossip relay of intact signed claims, resource bounds, and the real streaming wire shape."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import grpc
import pytest
import yaml

from tests.config_bootstrap import load_example_config
load_example_config()

from src.utils import uri_facts
from protos import celaut_pb2 as pb, celaut_pb2_grpc as rpc
from src.gateway.gateway import Gateway
from src.gateway.iterables import list_peers_iterable as server
from src.identity import node_identity as identity
from src.identity.transport_stack import declare_transport_stack
from src.manager import gossip, manager
from src.utils.bee_client import BeeClient
from src.utils.peer_gossip import gossip_limit, iter_gossip_peers, relayable_peer, signer_of
from tests.test_peer_identity_registration import _PeerFixture


def signed_peer(*addresses, ts=100, expiry=0, identity_index=0):
    """A Signed Peer, signed the way a real node signs it."""
    # Fixed test-only mnemonic, with separate children for independent identities.
    from mnemonic import Mnemonic
    from src.identity import schemas, signed as signed_mod
    mnemonic = Mnemonic("english").to_mnemonic(identity_index.to_bytes(16, "big"))
    pubkey, key = identity._cached_keypair(mnemonic)
    peer = pb.Peer(ts=ts)
    for address in addresses or ("8.8.8.8",):
        uri = peer.uri.add(ip=address, port=40001, facts=[uri_facts.expiry_fact(expiry)])
        # An address that declares no stack is not spoken to, so is not stored.
        declare_transport_stack(uri, prose=False)
    # The body holds the bibliography that the references of its descriptors index.
    body = signed_mod.body_for(
        peer, bytes.fromhex(pubkey), schemas.schema("celaut.Peer")).SerializeToString()
    return pb.Signed(body=body, signature=key.sign(body))


def tamper(envelope, change):
    """``envelope`` with ``change`` applied to its Peer, and the old signature kept."""
    body = pb.Signed.Body.FromString(envelope.body)
    peer = pb.Peer.FromString(body.content)
    change(peer)
    body.content = peer.SerializeToString()
    return pb.Signed(body=body.SerializeToString(), signature=envelope.signature)


def database(*peers):
    rows = {signer_of(peer): peer.SerializeToString() for peer in peers}
    sc = MagicMock()
    sc.get_peers_id.side_effect = lambda: list(rows)
    sc.get_peer_advertisement.side_effect = rows.get
    return sc, rows


@pytest.mark.parametrize("address", [
    "10.0.0.1", "192.168.1.2", "127.0.0.1", "169.254.1.1", "100.64.0.1",
    "::1", "fc00::1", "fe80::1", "localhost", "node.local", "node.example.com",
])
def test_private_and_dns_addresses_travel_inside_the_intact_signed_claim(address):
    # The signature covers every URI. Remove one and the claim is a forgery.
    peer = signed_peer("8.8.8.8", address)
    before = peer.SerializeToString()
    sc, _ = database(peer)
    result, = iter_gossip_peers(sc, 100)
    assert result.SerializeToString() == before
    assert manager.verified_peer_public_key(result) == signer_of(peer)


def test_public_claim_is_relayed_byte_for_byte_and_still_verifies():
    peer = signed_peer("8.8.8.8", "2606:4700:4700::1111")
    sc, rows = database(peer)
    result, = iter_gossip_peers(sc, 100)
    assert result.SerializeToString() == rows[signer_of(peer)]
    assert manager.verified_peer_public_key(result) == signer_of(peer)


def test_expiry_is_filtered_without_editing_signed_fields():
    expired = signed_peer(expiry=100)
    assert not relayable_peer(expired, signer_of(expired), now=100)
    live = signed_peer(expiry=101)
    assert relayable_peer(live, signer_of(live), now=100)
    forever = signed_peer(expiry=0)
    assert relayable_peer(forever, signer_of(forever), now=100)
    # Mixed expiry is still valid, but no URI can be removed from the signature.
    mixed = signed_peer("8.8.8.8", "1.1.1.1", expiry=101)
    mixed = tamper(mixed, lambda p: uri_facts.set_expiry(p.uri[1], 99))
    assert relayable_peer(mixed, signer_of(mixed), now=100)


def test_candidates_are_walked_in_a_fresh_random_order(monkeypatch):
    peers = [signed_peer(identity_index=i) for i in range(4)]
    sc, _ = database(*peers)
    orders = iter([[3, 2, 1, 0], [1, 0, 3, 2]])
    monkeypatch.setattr("src.utils.peer_gossip.random.sample",
                        lambda ids, k: [ids[i] for i in next(orders)])
    first = [signer_of(p) for p in iter_gossip_peers(sc, 2)]
    second = [signer_of(p) for p in iter_gossip_peers(sc, 2)]
    assert first == [signer_of(peers[3]), signer_of(peers[2])]
    assert second == [signer_of(peers[1]), signer_of(peers[0])]


def test_every_peer_past_the_cap_is_eventually_relayed():
    peers = [signed_peer(identity_index=i) for i in range(6)]
    sc, _ = database(*peers)
    seen = set()
    for _ in range(50):
        seen.update(signer_of(p) for p in iter_gossip_peers(sc, 2))
    assert seen == {signer_of(p) for p in peers}


def test_bad_rows_and_mismatched_identity_do_not_spoil_response():
    peer = signed_peer()
    sc, rows = database(peer)
    sc.get_peers_id.side_effect = lambda: ["bad", "missing", "wrong", signer_of(peer)]
    rows.update(bad=b"\xff", wrong=peer.SerializeToString())
    result, = iter_gossip_peers(sc, 1)
    assert result == peer
    assert list(iter_gossip_peers(sc, 0)) == []
    assert list(iter_gossip_peers(sc, 100, exclude_peer_id=signer_of(peer))) == []


def test_unsigned_and_addressless_claims_are_not_relayed():
    peer = signed_peer()
    peer.ClearField("signature")
    assert not relayable_peer(peer, signer_of(peer))
    peer = tamper(signed_peer(), lambda p: p.ClearField("uri"))
    assert not relayable_peer(peer, signer_of(peer))


@pytest.fixture
def tick(monkeypatch):
    settings = {}
    config = SimpleNamespace(get=lambda k, d=None: settings.get(k, d))
    peers = [signed_peer(identity_index=i) for i in range(4)]
    sc, rows = database(*peers)
    clock = [0.0]
    channel = MagicMock()
    monkeypatch.setattr(gossip, "_last_pull", None)
    monkeypatch.setattr(gossip, "_last_push", None)
    monkeypatch.setattr(gossip, "ConfigManager", lambda: config)
    monkeypatch.setattr(gossip, "SQLConnection", lambda: sc)
    monkeypatch.setattr(gossip.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gossip.random, "choice", lambda ids: ids[0])
    monkeypatch.setattr(gossip.random, "sample", lambda ids, k: list(ids))
    monkeypatch.setattr(gossip, "peer_channel", MagicMock(return_value=channel))
    register = MagicMock(return_value="accepted")
    monkeypatch.setattr(manager, "add_peer_instance", register)
    monkeypatch.setattr(manager, "accept_peer_refresh", MagicMock(side_effect=AssertionError("not a direct refresh")))
    monkeypatch.setattr(manager, "get_client_id_on_other_peer", MagicMock(return_value="test-client"))
    pull = MagicMock(side_effect=lambda *a, **kw: iter(peers[1:]))
    push = MagicMock(return_value=pb.RecursionGuard(token="OK"))
    monkeypatch.setattr(BeeClient, "list_peers", pull)
    monkeypatch.setattr(BeeClient, "introduce_peer", push)
    return SimpleNamespace(**locals())


def test_flags_are_independent_live_and_interval_clocks_are_separate(tick):
    tick.settings["communication.DISCOVER_PEERS_VIA_GOSSIP"] = False
    gossip.gossip_pull_tick()
    assert not tick.pull.called
    gossip.gossip_push_tick()
    assert tick.push.call_count == 3
    tick.settings["communication.DISCOVER_PEERS_VIA_GOSSIP"] = True
    gossip.gossip_pull_tick()
    assert tick.pull.call_count == 1
    gossip.gossip_pull_tick()
    gossip.gossip_push_tick()
    assert tick.pull.call_count == 1 and tick.push.call_count == 3
    tick.clock[0] = 300
    tick.settings["communication.SHARE_KNOWN_PEERS"] = False
    gossip.gossip_pull_tick()
    gossip.gossip_push_tick()
    assert tick.pull.call_count == 2 and tick.push.call_count == 3
    # A shorter interval edited live takes effect without restarting.
    tick.settings["communication.GOSSIP_INTERVAL_SECONDS"] = 5
    tick.clock[0] = 305
    gossip.gossip_pull_tick()
    assert tick.pull.call_count == 3


def test_pull_registers_third_parties_and_caps_even_bad_messages(tick):
    tick.settings["communication.MAX_PEERS_PER_GOSSIP_RESPONSE"] = 2
    tick.pull.side_effect = lambda *a, **kw: iter([object(), tick.peers[1], tick.peers[2]])
    gossip.gossip_pull_tick()
    tick.register.assert_called_once_with(peer=tick.peers[1], learned_via_gossip=True)
    manager.accept_peer_refresh.assert_not_called()
    tick.pull.assert_called_once_with(tick.channel, client_id="test-client", timeout=10)
    tick.channel.close.assert_called_once()


def test_pull_one_registration_failure_does_not_abort_stream(tick):
    tick.register.side_effect = [ValueError("bad"), None, "accepted"]
    gossip.gossip_pull_tick()
    assert tick.register.call_count == 3


def test_pull_stream_failure_closes_channel_and_backoffs(tick):
    def broken(*a, **kw):
        yield tick.peers[1]
        raise RuntimeError("broken stream")
    tick.pull.side_effect = broken
    gossip.gossip_pull_tick()
    gossip.gossip_pull_tick()
    assert tick.register.call_count == 1
    assert tick.pull.call_count == 1
    tick.channel.close.assert_called_once()


def test_pull_registers_private_claims_as_signed(tick):
    private = signed_peer("10.0.0.1", identity_index=5)
    tick.pull.side_effect = lambda *a, **kw: iter([private])
    gossip.gossip_pull_tick()
    tick.register.assert_called_once_with(peer=private, learned_via_gossip=True)


def test_pull_skips_our_own_relayed_advertisement(tick, monkeypatch):
    # B learned us from our own announcement and hands it straight back.
    monkeypatch.setattr(identity, "get_node_public_key_hex", lambda: signer_of(tick.peers[1]).upper())
    gossip.gossip_pull_tick()
    assert [c.kwargs["peer"] for c in tick.register.call_args_list] == tick.peers[2:]


def test_pull_closes_capped_generator(tick):
    closed = []
    def replies(*a, **kw):
        try:
            while True:
                yield tick.peers[1]
        finally:
            closed.append(True)
    tick.settings["communication.MAX_PEERS_PER_GOSSIP_RESPONSE"] = 1
    tick.pull.side_effect = replies
    gossip.gossip_pull_tick()
    assert tick.register.call_count == 1 and closed == [True]


def test_push_cap_excludes_target_and_keeps_signed_payload(tick):
    tick.settings["communication.MAX_PEERS_PER_GOSSIP_PUSH"] = 2
    gossip.gossip_push_tick()
    assert tick.push.call_count == 2
    for call, peer in zip(tick.push.call_args_list, tick.peers[1:3]):
        assert call.args[1].SerializeToString() == peer.SerializeToString()
        assert call.kwargs == dict(client_id="test-client", timeout=10)
    tick.channel.close.assert_called_once()


def test_push_relays_private_claims_intact_and_survives_refusal_and_error(tick):
    private = signed_peer("8.8.8.8", "192.168.1.1", identity_index=1)
    tick.rows[signer_of(private)] = private.SerializeToString()
    tick.push.side_effect = [RuntimeError("offline"), pb.Ack(accepted=False, reason="refused"), None]
    gossip.gossip_push_tick()
    assert tick.push.call_count == 3
    pushed = {signer_of(call.args[1]): call.args[1] for call in tick.push.call_args_list}
    assert pushed[signer_of(private)].SerializeToString() == private.SerializeToString()
    tick.channel.close.assert_called_once()


def test_push_total_deadline_stops_after_slow_call(tick):
    def slow(*args, **kwargs):
        tick.clock[0] += 11
        raise TimeoutError()
    tick.push.side_effect = slow
    gossip.gossip_push_tick()
    assert tick.push.call_count == 1


@pytest.mark.parametrize("value", [0, -1])
def test_zero_caps_do_not_even_dial(tick, value):
    tick.settings["communication.MAX_PEERS_PER_GOSSIP_RESPONSE"] = value
    tick.settings["communication.MAX_PEERS_PER_GOSSIP_PUSH"] = value
    gossip.gossip_pull_tick()
    gossip.gossip_push_tick()
    gossip.peer_channel.assert_not_called()


def test_empty_database_and_storage_failures_never_raise(tick):
    tick.sc.get_peers_id.side_effect = lambda: []
    gossip.gossip_pull_tick()
    gossip.gossip_push_tick()
    gossip.peer_channel.assert_not_called()
    tick.clock[0] = 300
    tick.sc.get_peers_id.side_effect = RuntimeError("storage unavailable")
    gossip.gossip_pull_tick()
    gossip.gossip_push_tick()
    gossip.peer_channel.assert_not_called()


@pytest.mark.parametrize("value", ["bad", None, float("inf")])
def test_bad_limits_use_default(value):
    assert gossip_limit(SimpleNamespace(get=lambda *args: value), "key", 100) == 100


def test_rpc_four_way_wiring_and_actual_gateway_handler():
    assert hasattr(rpc.GatewayServicer, "ListPeers")
    assert hasattr(Gateway, "ListPeers")
    channel = MagicMock()
    rpc.GatewayStub(channel)
    assert "/celaut.Gateway/ListPeers" in [c.args[0] for c in channel.stream_stream.call_args_list]
    grpc_server = MagicMock()
    rpc.add_GatewayServicer_to_server(MagicMock(), grpc_server)
    handlers = grpc_server.add_generic_rpc_handlers.call_args.args[0][0]
    assert "/celaut.Gateway/ListPeers" in handlers._method_handlers
    with patch("grpc.experimental.stream_stream", return_value="result") as call:
        assert rpc.Gateway.ListPeers(iter(()), "target") == "result"
        assert call.call_args.args[2] == "/celaut.Gateway/ListPeers"


# The first call moves two Signed Peers of 25 MB each as blocks. It costs about 3 s on the
# development machine: 0.5 s to write the blocks, 1.5 s for the stream and 1 s for the garbage
# collection that bee-rpc runs for each chunk file. The old limit of 2 s was set for a 3 KB
# message. The calls that answer with no peer, or with an error, still end at once.
TMO = 30


def test_live_grpc_multiple_messages_cap_empty_policy_and_auth(monkeypatch, tmp_path):
    """A Signed Peer holds about 25 MB of documents. The node sends them as bee-rpc blocks
    and the reader expands them from a block directory. The two sides of this test share one
    process, so they share one block directory. The directory is a temporary one, and it
    nests as deep as a node sends. The timeout is the limit for the call that moves the
    blocks (see TMO)."""
    from bee_rpc.utils import Enviroment
    monkeypatch.setattr(Enviroment, "block_dir", str(tmp_path) + "/")
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    peers = [signed_peer(identity_index=i) for i in range(3)]
    sc, rows = database(*peers)
    settings = {"communication.MAX_PEERS_PER_GOSSIP_RESPONSE": 2}
    monkeypatch.setattr("src.utils.peer_gossip.random.sample", lambda ids, k: list(ids))
    monkeypatch.setattr(server, "SQLConnection", lambda: sc)
    monkeypatch.setattr(server, "ConfigManager", lambda: SimpleNamespace(get=lambda k, d=None: settings.get(k, d)))
    def require(context, client):
        if client != "allowed":
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "client required")
    monkeypatch.setattr(server, "require_caller", require)
    grpc_server = grpc.server(ThreadPoolExecutor(max_workers=2))
    rpc.add_GatewayServicer_to_server(Gateway(), grpc_server)
    port = grpc_server.add_insecure_port("127.0.0.1:0")
    grpc_server.start()
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            received = list(BeeClient.list_peers(channel, client_id="allowed", timeout=TMO))
            assert received == peers[:2]
            assert all(manager.verified_peer_public_key(p) == signer_of(p) for p in received)
            settings["communication.SHARE_KNOWN_PEERS"] = False
            assert list(BeeClient.list_peers(channel, client_id="allowed", timeout=TMO)) == []
            with pytest.raises(grpc.RpcError):
                list(BeeClient.list_peers(channel, timeout=TMO))
    finally:
        grpc_server.stop(0).wait()


# Reuse the existing real SQLite fixture: no mock verifier/registration here.
class TestTransitiveRegistration(_PeerFixture):
    @pytest.fixture(autouse=True)
    def db(self):
        self.setUp()
        yield
        self.tearDown()

    def test_a_learns_c_from_b_and_cannot_be_pinned_backwards(self, monkeypatch):
        b = signed_peer(identity_index=1)
        c = signed_peer(identity_index=2)
        assert manager.add_peer_instance(b) == signer_of(b)
        d = signed_peer("10.0.0.1", identity_index=3)
        relay_db, _ = database(c, d)
        monkeypatch.setattr(gossip, "_last_pull", None)
        monkeypatch.setattr(gossip, "ConfigManager", lambda: SimpleNamespace(get=lambda k, d=None: d))
        monkeypatch.setattr(gossip, "SQLConnection", lambda: manager.sc)
        monkeypatch.setattr(manager, "get_client_id_on_other_peer", lambda **kw: "a-at-b")
        monkeypatch.setattr(gossip, "peer_channel", lambda **kw: MagicMock())
        monkeypatch.setattr(BeeClient, "list_peers", lambda *a, **kw: iter_gossip_peers(relay_db, 100))
        monkeypatch.setattr(manager, "accept_peer_refresh", MagicMock(side_effect=AssertionError("must not refresh B with C")))
        gossip.gossip_pull_tick()
        # D announces only a private address. B relays it intact, and A registers it.
        assert set(manager.sc.get_peers_id()) == {signer_of(b), signer_of(c), signer_of(d)}
        assert self._uris(signer_of(c)) == ["8.8.8.8"]
        # A fresher signed direct claim wins. Gossip of old C cannot undo it.
        fresh = signed_peer("1.1.1.1", identity_index=2, ts=200)
        assert manager.add_peer_instance(fresh) == signer_of(c)
        monkeypatch.setattr(gossip, "_last_pull", None)
        gossip.gossip_pull_tick()
        assert self._uris(signer_of(c)) == ["1.1.1.1"]
        # A tampered payment/address claim does not bypass the real verifier either.
        c = tamper(c, lambda p: setattr(p.uri[0], "ip", "9.9.9.9"))
        monkeypatch.setattr(BeeClient, "list_peers", lambda *a, **kw: iter([c]))
        monkeypatch.setattr(gossip, "_last_pull", None)
        gossip.gossip_pull_tick()
        assert self._uris(signer_of(c)) == ["1.1.1.1"]

    def _pull_from_b(self, monkeypatch, *claims):
        monkeypatch.setattr(gossip, "_last_pull", None)
        monkeypatch.setattr(gossip, "ConfigManager", lambda: SimpleNamespace(get=lambda k, d=None: d))
        monkeypatch.setattr(gossip, "SQLConnection", lambda: manager.sc)
        monkeypatch.setattr(manager, "get_client_id_on_other_peer", lambda **kw: "a-at-b")
        monkeypatch.setattr(gossip, "peer_channel", lambda **kw: MagicMock())
        monkeypatch.setattr(BeeClient, "list_peers", lambda *a, **kw: iter(claims))
        gossip.gossip_pull_tick()

    def test_a_never_registers_itself_from_b_s_list(self, monkeypatch):
        a = signed_peer(identity_index=4)
        b = signed_peer(identity_index=1)
        assert manager.add_peer_instance(b) == signer_of(b)
        monkeypatch.setattr(identity, "get_node_public_key_hex", lambda: signer_of(a).upper())
        # Bypass pull's own early skip: registration itself must refuse it too.
        monkeypatch.setattr(gossip, "relayable_peer", lambda *a: True)
        self._pull_from_b(monkeypatch, a)
        assert manager.sc.get_peers_id() == [signer_of(b)]
        # Direct IntroducePeer of our own key is refused (answered REFUSED) as well.
        assert manager.add_peer_instance(a) is None
        assert not manager.sc.peer_exists(peer_id=signer_of(a))

    def test_gossip_learned_peer_is_flagged_and_connect_or_payment_clears_it(self, monkeypatch):
        b = signed_peer(identity_index=1)
        c = signed_peer(identity_index=2)
        assert manager.add_peer_instance(b) == signer_of(b)
        self._pull_from_b(monkeypatch, b, c)
        assert not manager.sc.peer_learned_via_gossip(peer_id=signer_of(b))
        assert manager.sc.peer_learned_via_gossip(peer_id=signer_of(c))
        # A relayed claim about an already-connected peer never demotes it.
        fresher_b = signed_peer(identity_index=1, ts=300)
        self._pull_from_b(monkeypatch, fresher_b)
        assert not manager.sc.peer_learned_via_gossip(peer_id=signer_of(b))
        manager.sc.mark_peer_chosen(peer_id=signer_of(c))
        assert not manager.sc.peer_learned_via_gossip(peer_id=signer_of(c))

    def test_automatic_refill_funds_connected_peer_but_not_gossip_learned_one(self, monkeypatch):
        from src.manager import maintain
        b = signed_peer(identity_index=1)
        c = signed_peer(identity_index=2)
        assert manager.add_peer_instance(b) == signer_of(b)
        self._pull_from_b(monkeypatch, c)
        settings = {"network.DELEGATE_EXECUTION": True, "deposits.AUTOMATIC_REFILL": True}
        # On the class, not on the instance: env_manager is the ConfigManager singleton,
        # and undoing an instance patch leaves a bound `get` in its __dict__, which hides
        # every later class patch of ConfigManager.get in other test files.
        monkeypatch.setattr(type(maintain.env_manager), "get", lambda self, k, d=None: settings.get(k, d))
        monkeypatch.setattr(maintain, "is_peer_available", lambda **kw: True)
        monkeypatch.setattr(maintain, "balance_on_other_peer", lambda **kw: 0)
        monkeypatch.setattr(maintain, "matching_payment_system", lambda peer_id: MagicMock())
        monkeypatch.setattr(maintain, "refill_threshold_mu", lambda system: 200)
        monkeypatch.setattr(maintain, "full_deposit_mu", lambda system: 1000)
        payments = MagicMock()
        payments.increase_deposit_on_peer.return_value = True
        monkeypatch.setattr(maintain, "_payment_process_module", lambda: payments)
        maintain.peer_deposits()
        payments.increase_deposit_on_peer.assert_called_once_with(
            peer_id=signer_of(b), amount=1000, floor=True)
        # Once chosen (nodo connect / a manual payment), C is refilled like B.
        manager.sc.mark_peer_chosen(peer_id=signer_of(c))
        payments.reset_mock()
        maintain.peer_deposits()
        assert {call.kwargs["peer_id"] for call in payments.increase_deposit_on_peer.call_args_list} \
            == {signer_of(b), signer_of(c)}

    def test_every_introduce_peer_is_marked_learned_until_the_peer_is_chosen(self, monkeypatch):
        import src.gateway.gateway as gateway_module
        b = signed_peer(identity_index=1)
        c = signed_peer(identity_index=2)
        d = signed_peer(identity_index=3)
        assert manager.add_peer_instance(b) == signer_of(b)
        self.conn.execute("INSERT INTO clients (id, balance_mu) VALUES ('b-client', '0')")
        self.conn.execute("INSERT INTO clients (id, balance_mu) VALUES ('d-client', '0')")
        self.conn.execute("UPDATE peer SET local_client_id = 'b-client' WHERE id = ?", (signer_of(b),))
        self.conn.commit()
        monkeypatch.setattr(gateway_module, "require_caller", lambda context, client_id: client_id)
        for claim, client in ((c, "b-client"), (d, "d-client")):
            monkeypatch.setattr(gateway_module, "parse_with_client_skipping",
                                _skipping_parse(claim, client))
            list(Gateway().IntroducePeer(iter(()), MagicMock()))
        # Relay (B introduces C) and unassociated caller (D) are marked the same way.
        assert manager.sc.peer_learned_via_gossip(peer_id=signer_of(c))
        assert manager.sc.peer_learned_via_gossip(peer_id=signer_of(d))
        # The subject introducing itself is not a choice by this node either.
        e = signed_peer(identity_index=4)
        self.conn.execute("INSERT INTO clients (id, balance_mu) VALUES ('e-client', '0')")
        self.conn.commit()
        monkeypatch.setattr(gateway_module, "parse_with_client_skipping",
                            _skipping_parse(e, "e-client"))
        list(Gateway().IntroducePeer(iter(()), MagicMock()))
        assert manager.sc.peer_learned_via_gossip(peer_id=signer_of(e))
        # `nodo connect` marks it chosen, which is the only way to clear it.
        manager.sc.mark_peer_chosen(peer_id=signer_of(e))
        assert not manager.sc.peer_learned_via_gossip(peer_id=signer_of(e))


def _skipping_parse(payload, client):
    """A stand-in for parse_with_client_skipping: a generator that returns what it parsed."""
    def parse(*args, **kwargs):
        return payload, client
        yield  # makes this a generator
    return parse


def test_config_defaults():
    config = yaml.safe_load((Path(__file__).parents[1] / "config.example.yaml").read_text())["communication"]
    assert {key: config[key] for key in (
        "SHARE_KNOWN_PEERS", "DISCOVER_PEERS_VIA_GOSSIP", "MAX_PEERS_PER_GOSSIP_RESPONSE",
        "MAX_PEERS_PER_GOSSIP_PUSH", "GOSSIP_INTERVAL_SECONDS",
    )} == dict(SHARE_KNOWN_PEERS=True, DISCOVER_PEERS_VIA_GOSSIP=True,
              MAX_PEERS_PER_GOSSIP_RESPONSE=100, MAX_PEERS_PER_GOSSIP_PUSH=20,
              GOSSIP_INTERVAL_SECONDS=300)


def test_manager_pass_calls_both_self_gated_ticks(monkeypatch):
    from src.manager import maintain
    hooks = ("drain_wanted_inbox", "maintain_vmachines", "maintain_delegated_instances",
             "enforce_activity_window", "maintain_clients", "peer_deposits",
             "scheduler_tick", "energy_tick", "donations_tick", "onchain_reputation_tick",
             "announcement_change_tick", "gossip_pull_tick", "gossip_push_tick", "sleep")
    for name in hooks:
        monkeypatch.setattr(maintain, name, MagicMock())
    monkeypatch.setattr(maintain, "wanted_services", set())
    monkeypatch.setattr(maintain, "SHORT_INTERVAL_COUNT", 100)
    assert maintain._manager_pass(0) == 1
    maintain.gossip_pull_tick.assert_called_once_with()
    maintain.gossip_push_tick.assert_called_once_with()


def test_list_policy_off_does_not_read_advertisements(monkeypatch):
    context = MagicMock()
    config = SimpleNamespace(get=lambda k, d=None: False if k.endswith("SHARE_KNOWN_PEERS") else d)
    monkeypatch.setattr(server, "ConfigManager", lambda: config)
    db = MagicMock()
    monkeypatch.setattr(server, "SQLConnection", db)
    assert list(server.ListPeersIterable(iter(()), context)._peers()) == []
    db.assert_not_called()


@pytest.mark.parametrize("interval", [None, "invalid", float("nan"), float("inf"), 0, -1])
def test_bad_interval_falls_back_instead_of_hot_looping(tick, interval):
    tick.settings["communication.GOSSIP_INTERVAL_SECONDS"] = interval
    gossip.gossip_pull_tick()
    tick.clock[0] = 1
    gossip.gossip_pull_tick()
    assert tick.pull.call_count == 1
    tick.clock[0] = 300
    gossip.gossip_pull_tick()
    assert tick.pull.call_count == 2
