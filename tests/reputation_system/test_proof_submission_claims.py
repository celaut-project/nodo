"""A submission of the proof does not spend a claim box (#849).

The transaction runs with AppKit, the chain and the builder of a box replaced. The boxes
of the proof are written by hand (``ergo_boxes``).
"""
import json
import unittest
from unittest import mock

from tests.config_bootstrap import load_example_config

load_example_config()

from src.reputation_system.contracts.ergo import claim_box, opinion_types, transaction
from tests.reputation_system import ergo_boxes as boxes

SUPPLY = 1000
ERG = 10 ** 9
MIN = transaction.SAFE_MIN_BOX_VALUE
PEER = "ab" * 32
CLAIM = opinion_types.DESCRIPTOR_SUBSET


class _InputBox:
    def __init__(self, data):
        self.data = data

    def toJson(self, _pretty):
        return json.dumps(self.data)

    def getId(self):
        return self.data["boxId"]


class _List(list):
    def get(self, index):
        return self[index]


def proof_box(box_id, amount, value=MIN, **kwargs):
    box = boxes.proof_box(box_id=box_id, amount=amount, token=boxes.PROOF, **kwargs)
    box["value"] = value
    return box


def claim(box_id, amount, value=MIN):
    return proof_box(box_id, amount, value, r4=opinion_types.r4_of(CLAIM), r5=bytes(range(32)),
                     r6=boxes.R6_OBJECT_DIGEST)


class Submission:
    """One run of the transaction over ``held``, the boxes of the proof."""

    def __init__(self, held, objects, **kwargs):
        wallet = _InputBox({"boxId": "wallet", "value": 100 * ERG, "assets": []})
        ergo = mock.MagicMock()
        ergo.getInputBoxCovering.side_effect = lambda **query: (
            [_InputBox(box) for box in held] if query.get("tokenList") else [wallet])
        ergo.buildOutBox.return_value = []
        ergo.getMnemonic.return_value = ["words"]
        ergo.txId.return_value = "tx"
        appkit = mock.MagicMock()
        appkit.ErgoAppKit.return_value = ergo
        jpype = mock.MagicMock()
        jpype.java.util.ArrayList = _List
        self.written = []

        def build(**box):
            self.written.append(box)
            return box

        settings = {
            "ledgers.ergo.reputation.TOTAL_REPUTATION_TOKEN_AMOUNT": str(SUPPLY),
            "ledgers.ergo.reputation.REPUTATION_PROOF_ID": boxes.PROOF,
            "general_flags.SUBMIT_NETWORK_ADDRESS_TO_REPUTATION_PROOF": False,
        }
        with mock.patch.object(transaction, "ensure_ergpy_jvm"), \
                mock.patch.object(transaction, "require_java_module",
                                  side_effect=lambda name, **_: appkit if name == "ergpy.appkit" else jpype), \
                mock.patch.object(transaction, "_owner_proposition_bytes", return_value=boxes.OWNER), \
                mock.patch.object(transaction, "__build_proof_box", side_effect=build), \
                mock.patch.object(transaction.env_manager, "get",
                                  side_effect=lambda key, default=None: settings.get(key, default)), \
                mock.patch("src.identity.node_identity.get_node_public_key_hex",
                           return_value=boxes.NODE_ID), \
                mock.patch("src.reputation_system.contracts.ergo.utils.get_public_key"), \
                mock.patch("src.reputation_system.contracts.ergo.proof_validation."
                           "validate_reputation_proof_ownership", return_value=True):
            self.tx_id = getattr(transaction, "__create_reputation_proof_tx")(
                node_url="x", wallet_mnemonic="m", proof_id=boxes.PROOF, objects=objects, **kwargs)
        self.spent = [box.data["boxId"] for box in
                      ergo.buildUnsignedTransaction.call_args.kwargs["input_box"]]


class SubmissionTests(unittest.TestCase):

    def test_a_claim_box_stays_and_keeps_its_tokens(self):
        held = [proof_box("self", 1), proof_box("peer", SUPPLY - 11, r5=bytes.fromhex(PEER)),
                claim("claim", 10, value=3 * MIN)]
        found = Submission(held, [(PEER, SUPPLY - 1, None), (None, 1, None)])
        self.assertEqual(found.spent, ["wallet", "self", "peer"])
        self.assertEqual([box["token_amount"] for box in found.written], [SUPPLY - 11, 1])
        # The ERG of the claim box stays in that box: the new boxes do not count it.
        self.assertEqual([box["value"] for box in found.written], [MIN, MIN])

    def test_with_no_claim_box_all_the_tokens_go_to_the_opinions(self):
        held = [proof_box("self", 1), proof_box("peer", SUPPLY - 1, r5=bytes.fromhex(PEER))]
        found = Submission(held, [(PEER, SUPPLY - 1, None), (None, 1, None)])
        self.assertEqual(found.spent, ["wallet", "self", "peer"])
        self.assertEqual([box["token_amount"] for box in found.written], [SUPPLY - 1, 1])

    def test_equal_shares_for_and_against_keep_their_polarity(self):
        held = [proof_box("self", 1), proof_box("peer", SUPPLY - 1, r5=bytes.fromhex(PEER))]
        found = Submission(held, [(PEER, 500, None), (PEER, -499, None), (None, 1, None)])
        self.assertEqual([box["token_amount"] for box in found.written], [500, -499, 1])


class NewClaimTests(unittest.TestCase):
    OBJECTS = [(PEER, SUPPLY - 1, None), (None, 1, None)]

    def held(self, *claims):
        used = sum(int(box["assets"][0]["amount"]) for box in claims)
        return [proof_box("self", 1),
                proof_box("peer", SUPPLY - 1 - used, r5=bytes.fromhex(PEER)), *claims]

    def test_a_new_claim_takes_its_tokens_from_the_peers(self):
        new = claim_box.Claim(CLAIM, "cd" * 32, 7, False)
        found = Submission(self.held(), self.OBJECTS, claims=[new])
        self.assertEqual([box["token_amount"] for box in found.written], [SUPPLY - 8, 1, -7])
        self.assertEqual(found.written[-1]["assigned_object"], {"type": CLAIM, "value": "cd" * 32})
        self.assertEqual(found.written[-1]["value"], MIN)

    def test_a_replaced_claim_box_is_spent(self):
        old = bytes(range(32)).hex()
        new = claim_box.Claim(CLAIM, "cd" * 32, 7, True, frozenset({old}))
        found = Submission(self.held(claim("claim", 10)), self.OBJECTS, claims=[new])
        self.assertEqual(found.spent, ["wallet", "self", "peer", "claim"])
        self.assertEqual([box["token_amount"] for box in found.written], [SUPPLY - 8, 1, 7])

    def test_a_locked_claim_box_stays(self):
        locked = claim("claim", 10)
        locked["additionalRegisters"]["R6"] = boxes.register("3d55010100")
        old = bytes(range(32)).hex()
        new = claim_box.Claim(CLAIM, "cd" * 32, 7, True, frozenset({old}))
        found = Submission(self.held(locked), self.OBJECTS, claims=[new])
        self.assertNotIn("claim", found.spent)
        self.assertEqual([box["token_amount"] for box in found.written], [SUPPLY - 18, 1, 7])

    def test_more_tokens_than_the_proof_has_are_refused(self):
        for amount in (SUPPLY, SUPPLY - 1, 0):
            with self.assertRaises(ValueError):
                Submission(self.held(), self.OBJECTS,
                           claims=[claim_box.Claim(CLAIM, "cd" * 32, amount, True)])
        with self.assertRaises(ValueError):
            Submission([proof_box("self", SUPPLY)], [(None, SUPPLY, None)],
                       claims=[claim_box.Claim(CLAIM, "cd" * 32, SUPPLY, True)])


if __name__ == "__main__":
    unittest.main()
