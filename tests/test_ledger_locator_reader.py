"""The reader of the locators on Ergo (issue #732): what it skips before it connects, and what
it accepts after.

The boxes are written by hand (``tests/reputation_system/ergo_boxes.py``) and the explorer,
the ERG of a proof and the connection are replaced. The signature of the ``Peer`` is real."""
import functools
import time
from unittest.mock import MagicMock, patch

import pytest

from tests.config_bootstrap import load_example_config
load_example_config()

from src.reputation_system.contracts.ergo import locator, opinion_types, peers as ergo_peers
from src.reputation_system.contracts.ergo import utils as ergo_utils
from src.reputation_system.contracts.ergo.proof_box import object_key
from src.reputation_system.envs import REPUTATION_PROOF_ERGO_TREE
from src.utils.peer_gossip import signer_of
from tests.reputation_system import ergo_boxes as boxes
from tests.test_ledger_peer_discovery import signed_peer as _signed_peer


@functools.lru_cache(maxsize=None)
def signed_peer(identity_index=1):
    """The Signed Peer of a node. Made one time: the keys cost time."""
    return _signed_peer(identity_index=identity_index)

ERG = 10 ** 9
FAR = time.monotonic() + 3600
PATH = locator.path_for_host("8.8.8.8")


def key_of(index: int) -> bytes:
    return bytes.fromhex(signer_of(signed_peer(identity_index=index)))


@functools.lru_cache(maxsize=None)
def _index_of_key() -> dict:
    return {object_key(key_of(index)): index for index in range(1, 16)}


def content(ip="8.8.8.8", port=40001, path=PATH) -> bytes:
    return locator.encode(locator.Locator(ip, tuple(path), port))


def box(index=1, *, ip="8.8.8.8", port=40001, proof="a1" * 32, amount=1, box_id=None,
        by_digest=False, positive=True, by_id=False, r4=opinion_types.CELAUT_NODE_LOCATOR_R4,
        raw=None, tree=REPUTATION_PROOF_ERGO_TREE, path=PATH):
    """The box of a locator of the node ``index``."""
    key = key_of(index)
    r9 = content(ip, port, path) if raw is None else raw
    return boxes.proof_box(
        r4=r4, r5=object_key(key) if by_digest else key,
        r6=boxes.R6_OBJECT_DIGEST if by_digest else (boxes.R6_FALSE_TRUE if by_id else boxes.R6_FALSE_FALSE),
        r8=boxes.BOOLEAN_TRUE if positive else boxes.BOOLEAN_FALSE,
        r9=r9, token=proof, amount=amount, ergo_tree=tree,
        box_id=box_id or f"box-{index}-{ip}-{port}-{proof[:4]}",
    )


class Chain:
    """A fake explorer and a fake network: the boxes, the ERG of each proof, and what each
    address answers (a ``Signed`` Peer, or an exception)."""

    def __init__(self, found, standing=ERG, peers=None):
        self.found = found
        self.standing = standing
        self.peers = peers or {}
        self.fetched = []

    def fetch(self, address, expected_key, deadline=None):
        self.fetched.append((address.ip, address.port))
        answer = self.peers.get((address.ip, address.port), "default")
        if isinstance(answer, Exception):
            raise answer
        if answer == "default":
            index = _index_of_key().get(expected_key)
            return signed_peer(identity_index=index) if index else None
        return answer

    def read(self, limit=10, exclude=frozenset(), accept=None, deadline=FAR):
        standing = self.standing if callable(self.standing) else (lambda proof: self.standing)
        with patch.object(ergo_peers, "_opinion_boxes", return_value=iter(self.found)), \
                patch.object(ergo_peers, "explorer_api_url", return_value="http://explorer"), \
                patch.object(ergo_peers, "proof_standing",
                             side_effect=lambda url, proof, deadline=None:
                             MagicMock(contract_nanoerg=standing(proof))), \
                patch.object(ergo_peers, "fetch_peer", side_effect=self.fetch):
            return ergo_peers.well_reputed_peers(limit, deadline, exclude, accept=accept)


def signers(claims):
    return sorted(signer_of(claim) for claim in claims)


# ----- what it takes --------------------------------------------------------------------

def test_it_connects_to_the_address_and_returns_the_peer_that_the_object_signs():
    chain = Chain([box(1), box(2, ip="1.1.1.1")])
    claims = chain.read()
    assert signers(claims) == sorted([signer_of(signed_peer(identity_index=1)),
                                      signer_of(signed_peer(identity_index=2))])
    assert sorted(chain.fetched) == [("1.1.1.1", 40001), ("8.8.8.8", 40001)]


def test_a_locator_in_the_mode_digest_gives_the_peer_whose_key_is_the_object():
    chain = Chain([box(1, by_digest=True)])
    assert signers(chain.read()) == [signer_of(signed_peer(identity_index=1))]


def test_the_search_asks_the_explorer_for_the_type_of_the_locator():
    with patch.object(ergo_peers, "_opinion_boxes", return_value=iter([])) as search, \
            patch.object(ergo_peers, "explorer_api_url", return_value="u"):
        assert ergo_peers.well_reputed_peers(5, FAR) == []
    assert search.call_args.args[1] == {"R4": opinion_types.CELAUT_NODE_LOCATOR_R4.hex()}


def test_the_maximum_and_the_zero_limit_are_respected():
    chain = Chain([box(i, ip=f"8.8.8.{i}") for i in range(1, 6)])
    assert len(chain.read(limit=2)) == 2
    assert Chain([box(1)]).read(limit=0) == []


# ----- what it skips before it connects -------------------------------------------------

@pytest.mark.parametrize("make", [
    lambda: box(1, ip="10.0.0.1"),
    lambda: box(1, ip="127.0.0.1"),
    lambda: box(1, ip="node.local"),
    lambda: box(1, ip="127.1"),
    lambda: box(1, positive=False),                      # a negative locator
    lambda: box(1, by_id=True),                          # the content is only a digest
    lambda: box(1, r4=opinion_types.CELAUT_NODE_R4),     # another type
    lambda: box(1, tree="0008cd" + "02" * 33),           # not at the contract
    lambda: box(1, raw=b"ip=8.8.8.8\npath=x\nport=1"),   # not a locator
    lambda: box(1, raw=b""),
    lambda: box(1, path=PATH[:-1]),                      # a stack that this node does not speak
    lambda: box(1, path=PATH[::-1]),
], ids=["private", "loopback", "local-name", "short-ipv4", "negative", "mode-id", "type",
        "contract", "garbage", "empty", "short-path", "other-path"])
def test_a_box_that_cannot_be_used_costs_no_connection(make):
    chain = Chain([make()])
    assert chain.read() == [] and chain.fetched == []


def test_a_box_that_cannot_be_read_does_not_stop_the_others():
    chain = Chain([None, {"boxId": "x"}, "text", box(1)])
    assert signers(chain.read()) == [signer_of(signed_peer(identity_index=1))]


def test_a_node_that_the_caller_has_costs_no_connection():
    peer_id = signer_of(signed_peer(identity_index=1))
    chain = Chain([box(1), box(2, ip="1.1.1.1")])
    claims = chain.read(exclude=frozenset({peer_id}))
    assert signers(claims) == [signer_of(signed_peer(identity_index=2))]
    assert chain.fetched == [("1.1.1.1", 40001)]


def test_a_node_that_the_caller_has_is_skipped_also_when_its_locator_is_in_the_mode_digest():
    peer_id = signer_of(signed_peer(identity_index=1))
    chain = Chain([box(1, by_digest=True)])
    assert chain.read(exclude=frozenset({peer_id})) == [] and chain.fetched == []


def test_an_excluded_id_that_is_not_base_16_is_ignored():
    assert len(Chain([box(1)]).read(exclude=frozenset({"zz", ""}))) == 1


# ----- the filter of ERG ----------------------------------------------------------------

def test_a_proof_with_too_little_erg_locked_costs_no_connection():
    chain = Chain([box(1)], standing=ERG // 10 - 1)
    assert chain.read() == [] and chain.fetched == []


def test_the_minimum_of_erg_is_the_setting():
    with patch.object(ergo_peers, "min_locked_nanoerg", return_value=5 * ERG):
        assert Chain([box(1)], standing=4 * ERG).read() == []
        assert len(Chain([box(1)], standing=5 * ERG).read()) == 1


def test_a_proof_that_cannot_be_read_is_skipped_and_the_others_go_on():
    unreadable = "ba" * 32

    def standing(proof):
        if proof == unreadable:
            raise RuntimeError("explorer")
        return ERG

    chain = Chain([box(2, proof=unreadable, ip="1.1.1.1"), box(1, proof="a1" * 32)], standing=standing)
    assert signers(chain.read()) == [signer_of(signed_peer(identity_index=1))]
    assert chain.fetched == [("8.8.8.8", 40001)]


def test_a_copy_of_a_locator_in_a_proof_without_erg_does_not_hide_the_one_that_has_it():
    poor, rich = "11" * 32, "22" * 32
    chain = Chain([box(1, proof=poor, box_id="copy"), box(1, proof=rich, box_id="real")],
                  standing=lambda proof: ERG if proof == rich else 0)
    assert signers(chain.read()) == [signer_of(signed_peer(identity_index=1))]


# ----- the limit of each proof ----------------------------------------------------------

def test_one_proof_gives_only_its_heaviest_locators():
    found = [box(i, ip=f"8.8.8.{i}", amount=i, proof="a1" * 32) for i in range(1, 8)]
    chain = Chain(found)
    claims = chain.read(limit=10)
    assert len(claims) == ergo_peers.MAX_LOCATORS_PER_PROOF == 3
    assert sorted(chain.fetched) == [("8.8.8.5", 40001), ("8.8.8.6", 40001), ("8.8.8.7", 40001)]


def test_a_second_proof_gives_its_own_locators():
    found = [box(i, ip=f"8.8.8.{i}", proof="a1" * 32) for i in range(1, 5)] \
        + [box(i, ip=f"8.8.4.{i}", proof="b2" * 32) for i in range(10, 14)]
    assert len(Chain(found).read(limit=20)) == 6


def test_the_nodes_are_tried_in_a_random_order():
    found = [box(i, ip=f"8.8.8.{i}", proof=f"{i:02x}" * 32) for i in range(1, 9)]
    orders = set()
    for _ in range(40):
        chain = Chain(found)
        chain.read(limit=20)
        orders.add(tuple(chain.fetched))
    assert len(orders) > 1


# ----- what the address gives -----------------------------------------------------------

def _fetch_with(peer, certificate_id):
    channel = MagicMock()
    with patch("src.identity.grpc_transport.channel_and_peer_id", return_value=(channel, certificate_id)), \
            patch("src.manager.manager.mint_client_id_on_channel", return_value="client"), \
            patch("src.utils.bee_client.BeeClient.get_peer_info", return_value=peer):
        found = ergo_peers.fetch_peer(locator.Locator("8.8.8.8", PATH, 40001), object_key(key_of(1)))
    assert channel.close.called
    return found


def test_fetch_accepts_the_peer_that_the_object_signs():
    peer = signed_peer(identity_index=1)
    assert _fetch_with(peer, signer_of(peer)) is peer


def test_fetch_refuses_a_peer_that_the_object_does_not_sign():
    other = signed_peer(identity_index=2)
    assert _fetch_with(other, signer_of(other)) is None


def test_fetch_refuses_a_peer_with_a_bad_signature():
    forged = signed_peer(identity_index=1)
    forged.signature = bytes(64)
    assert _fetch_with(forged, signer_of(forged)) is None


def test_fetch_refuses_an_address_whose_certificate_holds_another_key():
    peer = signed_peer(identity_index=1)
    assert _fetch_with(peer, signer_of(signed_peer(identity_index=2))) is None


def test_fetch_refuses_an_address_that_gives_no_peer():
    assert _fetch_with(None, signer_of(signed_peer(identity_index=1))) is None


def test_fetch_connects_with_the_target_of_the_locator_and_closes_the_channel_on_an_error():
    channel = MagicMock()
    with patch("src.identity.grpc_transport.channel_and_peer_id", return_value=(channel, "k")) as dial, \
            patch("src.manager.manager.mint_client_id_on_channel", side_effect=RuntimeError("down")):
        with pytest.raises(RuntimeError):
            ergo_peers.fetch_peer(locator.Locator("2001:4860:4860::8888", PATH, 40001), b"")
    dial.assert_called_once_with("[2001:4860:4860::8888]:40001", timeout=None)
    assert channel.close.called


# ----- a false locator ------------------------------------------------------------------

def test_a_false_locator_costs_one_try_and_stops_no_other():
    chain = Chain(
        [box(1, ip="1.1.1.1"), box(2, ip="2.2.2.2"), box(3, ip="3.3.3.3")],
        peers={("1.1.1.1", 40001): ConnectionError("refused"), ("2.2.2.2", 40001): None},
    )
    claims = chain.read()
    assert signers(claims) == [signer_of(signed_peer(identity_index=3))]
    assert len(chain.fetched) == 3


def test_a_node_with_a_false_locator_and_a_true_one_is_found_by_the_true_one():
    chain = Chain(
        [box(1, ip="1.1.1.1", proof="11" * 32), box(1, ip="2.2.2.2", proof="22" * 32)],
        peers={("1.1.1.1", 40001): ConnectionError("old"), ("2.2.2.2", 40001): "default"},
    )
    claims = chain.read()
    assert signers(claims) == [signer_of(signed_peer(identity_index=1))]


def test_one_locator_of_a_node_is_enough_and_the_others_are_not_tried():
    chain = Chain([box(1, ip="1.1.1.1", proof="11" * 32), box(1, ip="2.2.2.2", proof="22" * 32)])
    assert len(chain.read()) == 1 and len(chain.fetched) == 1


def test_an_expired_claim_is_refused_by_the_caller_and_takes_no_slot():
    from src.manager import ledger_discovery as discovery

    expired = signer_of(signed_peer(identity_index=1))
    chain = Chain([box(1), box(2, ip="1.1.1.1")])
    # relayable_peer is the check of the expiry of the addresses of a claim.
    with patch.object(discovery, "relayable_peer",
                      side_effect=lambda peer, key: key != expired):
        claims = chain.read(limit=1, accept=lambda peer: discovery.acceptable_claim(peer, own_key=""))
    assert signers(claims) == [signer_of(signed_peer(identity_index=2))]


def test_a_claim_that_the_caller_refuses_is_not_returned_and_the_next_one_is_tried():
    first = signer_of(signed_peer(identity_index=1))
    chain = Chain([box(1), box(2, ip="1.1.1.1")])
    claims = chain.read(limit=1, accept=lambda peer: signer_of(peer) != first)
    assert signers(claims) == [signer_of(signed_peer(identity_index=2))]


def test_the_read_stops_at_the_deadline():
    chain = Chain([box(1)])
    assert chain.read(deadline=time.monotonic() - 1) == [] and chain.fetched == []


# ----- the ERG of a proof with no opinion about a peer (issue #787) ----------------------

def _new_node_proof(locked, tree=REPUTATION_PROOF_ERGO_TREE):
    """The boxes of the proof of a node with no peers: one token in each of its two locators,
    and the rest of the supply, with the ERG of ``nodo reputation lock``, in the reserve box
    (R5 is the proof token id). ``tree`` is where the reserve box is."""
    proof = "a1" * 32
    found = [box(1, ip=ip, proof=proof) for ip in ("8.8.8.8", "1.1.1.1")]
    for one in found:
        one["value"] = ERG // 1000
    reserve = boxes.proof_box(
        r4=opinion_types.CELAUT_NODE_R4, r5=bytes.fromhex(proof), r6=boxes.R6_FALSE_FALSE,
        r8=boxes.BOOLEAN_TRUE, r9=b"", token=proof, amount=10 ** 9 - 2, ergo_tree=tree,
        box_id="reserve")
    reserve["value"] = locked
    return proof, found, [reserve] + found


def _read_with_real_standing(found, proof_boxes):
    chain = Chain(found)
    with patch.object(ergo_peers, "_opinion_boxes", return_value=iter(found)), \
            patch.object(ergo_peers, "explorer_api_url", return_value="http://explorer"), \
            patch.object(ergo_utils, "iter_unspent_boxes_by_token",
                         side_effect=lambda *a, **k: iter(proof_boxes)), \
            patch.object(ergo_peers, "fetch_peer", side_effect=chain.fetch):
        return ergo_peers.well_reputed_peers(10, FAR)


def test_the_erg_of_a_node_with_no_peers_is_behind_no_opinion():
    # 0.102 ERG at the contract, and 2 / 10^9 of it (0 nanoERG) behind the opinions.
    proof, _, proof_boxes = _new_node_proof(ERG // 10)
    with patch.object(ergo_utils, "iter_unspent_boxes_by_token",
                      side_effect=lambda *a, **k: iter(proof_boxes)):
        standing = ergo_utils.proof_standing("http://explorer", proof)
    assert (standing.assigned_amount, standing.reserved_amount) == (2, 10 ** 9 - 2)
    assert standing.contract_nanoerg == 102 * ERG // 1000
    assert standing.burned_nanoerg == 0


def test_a_node_with_no_opinion_about_a_peer_is_found():
    _, found, proof_boxes = _new_node_proof(ERG // 10)
    assert signers(_read_with_real_standing(found, proof_boxes)) == [
        signer_of(signed_peer(identity_index=1))]


def test_a_node_with_no_opinion_and_too_little_erg_is_not_found():
    # 0.09 ERG in the reserve and 0.002 ERG in the locators: less than 0.1 ERG.
    _, found, proof_boxes = _new_node_proof(9 * ERG // 100)
    assert _read_with_real_standing(found, proof_boxes) == []


def test_erg_that_is_not_at_the_contract_does_not_pass_the_filter():
    _, found, proof_boxes = _new_node_proof(10 * ERG, tree="0008cd" + "33" * 33)
    assert _read_with_real_standing(found, proof_boxes) == []
