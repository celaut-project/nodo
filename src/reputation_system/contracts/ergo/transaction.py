import json
from typing import List, Optional, Sequence, Tuple, TypedDict

from src.reputation_system.contracts.ergo import locator
from src.reputation_system.contracts.ergo.proof_box import object_key, parse_proof_box
from src.reputation_system.contracts.ergo import opinion_types
from src.reputation_system.envs import REPUTATION_PROOF_ADDRESS
from src.utils.config import ConfigManager
from src.utils.ergo_node_url import ergo_node_url_problem
from src.utils.java_dependency import ensure_ergpy_jvm, require_java_module
from src.utils.logger import LOGGER


# Constants
env_manager = ConfigManager()
ERGO_NODE_URL = lambda: env_manager.get("ledgers.ergo.NODE_URL")
DEFAULT_FEE = 1_000_000
SAFE_MIN_BOX_VALUE = 1_000_000
DEFAULT_TOKEN_AMOUNT = int(env_manager.get('ledgers.ergo.reputation.TOTAL_REPUTATION_TOKEN_AMOUNT'))

# The most bytes of content that nodo writes in R9 (mode inline). An Ergo box holds at most
# 4096 bytes in all, and each byte pays storage rent. A bigger content needs the mode id: R9
# holds its digest, and the file must be available by that digest. Nodo cannot publish a
# file by its digest yet (contract/PENDING.md), so it refuses a bigger content.
MAX_INLINE_CONTENT_BYTES = 2048

# The most bytes of object that nodo writes in R5 in mode raw. The types of a node have 32
# bytes, or more if the key of a signature scheme is large. The type plain-text has the
# text of the object, with no limit of its own, and a box of Ergo has at most 4096 bytes in
# all. A bigger object goes in mode digest: R5 holds its blake2b-256 digest, and the
# readers of the boxes of the object ask for the two forms.
MAX_OBJECT_BYTES = 1024


class ContentNeedsModeId(ValueError):
    """The content does not fit in R9 in mode inline, and nodo cannot write the mode id."""


class ProofObject(TypedDict):
    #: The name of the opinion type, from ``opinion_types``.
    type: str
    #: The object as text: the ``peer_id`` for the types of a node, the text for ``plain-text``.
    #: For the types of a pair of descriptors, the digest of the ``Signed``
    #: (``claim_box.proof_object``).
    value: str


def require_inline(content: bytes) -> None:
    """Raise :class:`ContentNeedsModeId` if the content does not fit in R9 in mode inline.

    The content of a box has at most ``MAX_INLINE_CONTENT_BYTES`` bytes. A bigger content
    needs the mode id, and nodo has no way to publish a file by its digest, so it writes no
    box.
    """
    if len(content) > MAX_INLINE_CONTENT_BYTES:
        raise ContentNeedsModeId(
            f"The content has {len(content)} bytes, more than {MAX_INLINE_CONTENT_BYTES}. "
            "It needs the mode id (R9 holds its digest), and this node cannot publish a "
            "file by its digest yet, so the box is not written."
        )


def __input_box_to_dict(input_box) -> dict:
    return json.loads(str(input_box.toJson(True)))


def _owner_proposition_bytes(sender_address) -> bytes:
    from src.reputation_system.contracts.ergo.utils import owner_proposition_bytes

    return owner_proposition_bytes(sender_address)


def _java_bytes(jpype, data: bytes):
    """Wrap Python ``bytes`` (0–255) as a Java signed ``byte[]`` for ErgoValue.of."""
    return jpype.JArray(jpype.JByte)(data)


LOCKED_ERG_KEY = "ledgers.ergo.reputation.LOCKED_ERG"
NANOERG_PER_ERG = 10 ** 9


def locked_target_nanoerg() -> int:
    """``ledgers.ergo.reputation.LOCKED_ERG`` in nanoERG: the ERG this node keeps locked in
    its own proof. 0 when it is not set or not a number of ERG."""
    from decimal import Decimal, InvalidOperation

    raw = env_manager.get(LOCKED_ERG_KEY, "0")
    try:
        value = Decimal(str(raw if raw not in (None, "") else "0").strip())
        if not value.is_finite() or value < 0:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        LOGGER(f"{LOCKED_ERG_KEY} is {raw!r}, not a number of ERG; locking nothing more.")
        return 0
    return int(value * NANOERG_PER_ERG)


def proof_box_values(count: int, self_index: int, proof_in: int, target: int) -> List[int]:
    """The nanoERG of each of the ``count`` proof boxes that a transaction writes.

    Each box has ``SAFE_MIN_BOX_VALUE``. The box at ``self_index`` (the node's own
    declaration) also keeps the ERG that is locked:

    * at least ``target`` (``LOCKED_ERG``);
    * at least what the proof's boxes held before (``proof_in``) less the other boxes.
      The contract requires ``totalNativeOut >= totalNativeIn`` across the proof's
      boxes, so the locked ERG can only stay or grow. A lower ``LOCKED_ERG`` does not
      take any ERG back.
    """
    if count <= 0:
        return []
    others = (count - 1) * SAFE_MIN_BOX_VALUE
    values = [SAFE_MIN_BOX_VALUE] * count
    values[min(max(self_index, 0), count - 1)] = max(
        SAFE_MIN_BOX_VALUE, int(target), int(proof_in) - others
    )
    return values


def wallet_need(values: List[int], proof_in: int, fee: int) -> int:
    """The nanoERG that the wallet must put in: the proof boxes and the fee, less what
    the proof's own boxes bring in."""
    return max(0, int(fee) + sum(values) - int(proof_in))


def __build_proof_box(
    ergo,
    proof_id: str,
    sender_address,
    token_amount: int = DEFAULT_TOKEN_AMOUNT,
    assigned_object: Optional[ProofObject] = None,
    content: bytes = b"",
    value: int = SAFE_MIN_BOX_VALUE,
):
    """One box of the proof, with the registers of the contract.

    The box is never locked. The modes are chosen for each box. R5 is the object (mode raw),
    as long as it fits (``MAX_OBJECT_BYTES``), and else its digest (mode digest). R9 is the
    content (mode inline), as long as it fits (``MAX_INLINE_CONTENT_BYTES``). A bigger content
    raises :class:`ContentNeedsModeId` and no box is built.

    For the types of a pair of descriptors, R5 is the digest of the ``Signed`` that holds
    the opinion, in mode digest, and R9 is empty: the reader takes the object and the
    content from that ``Signed``. A content raises ValueError.
    """
    type_name = assigned_object["type"] if assigned_object else opinion_types.PLAIN_TEXT
    # Both raise a ValueError before anything is built.
    r4 = opinion_types.r4_of(type_name)
    r5 = opinion_types.object_to_bytes(type_name, assigned_object["value"] if assigned_object else "")
    content = bytes(content or b"")
    if type_name in opinion_types.PAIR_OBJECT_TYPES:
        if content:
            raise ValueError("The box of a claim has no content: it is in the Signed")
        object_by_digest = True     # R5 is already the digest of the Signed
    else:
        object_by_digest = len(r5) > MAX_OBJECT_BYTES
        if object_by_digest:
            r5 = object_key(r5)
    require_inline(content)

    jpype = require_java_module("jpype", feature="Ergo reputation")
    org_appkit = jpype.JPackage("org").ergoplatform.appkit
    LOGGER(f"Building proof box with token amount {token_amount}")

    owner_proposition = _owner_proposition_bytes(sender_address)
    try:
        ergo_token_cls = org_appkit.ErgoToken
    except AttributeError:
        ergo_token_cls = jpype.JPackage("org").ergoplatform.sdk.ErgoToken

    def boolean(flag: bool):
        return org_appkit.ErgoValue.of(jpype.JBoolean(bool(flag)))

    return ergo._ctx.newTxBuilder() \
            .outBoxBuilder() \
                .value(int(value)) \
                .tokens([ergo_token_cls(proof_id, jpype.JLong(abs(int(token_amount))))]) \
                .registers([
                    org_appkit.ErgoValue.of(_java_bytes(jpype, r4)),                                 # R4: digest of the formal of the type
                    org_appkit.ErgoValue.of(_java_bytes(jpype, r5)),                                 # R5: the object as the type gives it, or its digest
                    org_appkit.ErgoValue.pairOf(                                                     # R6: (locked, (object_digest, content_digest))
                        boolean(False),                                                              #     not locked
                        org_appkit.ErgoValue.pairOf(boolean(object_by_digest), boolean(False)),      #     mode of R5, mode inline
                    ),
                    org_appkit.ErgoValue.of(_java_bytes(jpype, owner_proposition)),                  # R7: raw propositionBytes of the owner
                    boolean(int(token_amount) >= 0),                                                 # R8: positive (sign of the amount)
                    org_appkit.ErgoValue.of(_java_bytes(jpype, content)),                            # R9: the content
                ]) \
                .contract(org_appkit.Address.create(REPUTATION_PROOF_ADDRESS).toErgoContract()) \
                .build()


def __create_reputation_proof_tx(node_url: str, wallet_mnemonic: str, proof_id: Optional[str],
                                 objects: List[Tuple[Optional[str], int, Optional[bytes]]],
                                 claims: Sequence = ()):
    ensure_ergpy_jvm(feature="Ergo reputation")
    appkit = require_java_module("ergpy.appkit", feature="Ergo reputation")
    jpype = require_java_module("jpype", feature="Ergo reputation")
    org_appkit = jpype.JPackage("org").ergoplatform.appkit
    from src.reputation_system.contracts.ergo.proof_validation import validate_reputation_proof_ownership
    from src.reputation_system.contracts.ergo.utils import get_public_key

    ergo = appkit.ErgoAppKit(node_url=node_url)
    fee = DEFAULT_FEE
    target = locked_target_nanoerg()
    if any(claim.amount < 1 for claim in claims):
        raise ValueError("A claim needs one token of the proof or more.")
    expected_total_reputation = int(env_manager.get('ledgers.ergo.reputation.TOTAL_REPUTATION_TOKEN_AMOUNT'))
    # With no peer to publish, the node box holds the whole supply.
    if not any(obj[0] for obj in objects):
        objects = [(None, expected_total_reputation, objects[0][2])]
    self_index = next((i for i, obj in enumerate(objects) if not obj[0]), 0)

    sender_address = get_public_key(wallet_mnemonic)
    LOGGER(f"Sender address -> {sender_address.toString()}")

    # The locators of this node (issue #732): one box for each global address of its
    # gateway, if the setting says so. They are boxes of the proof, but they are not part
    # of the split of the tokens among the opinions: a locator that did not change stays
    # where it is, and the transaction does not spend it (``locator.plan``).
    from src.identity.node_identity import get_node_public_key_hex

    node_public_key = get_node_public_key_hex()
    if not node_public_key:
        raise Exception(
            "No node identity public key available (identity.MNEMONIC); "
            "cannot address a reputation opinion."
        )
    publish_locators = bool(env_manager.get(locator.PUBLISH_KEY, True))
    wanted_locators = locator.own_contents() if publish_locators else []

    # The most the wallet can have to put in: a new proof (nothing comes in from the
    # proof's boxes), plus one change box and the minimum left to the change of AppKit.
    most_needed = wallet_need(
        proof_box_values(len(objects), self_index, 0, target)
        + [SAFE_MIN_BOX_VALUE] * (len(wanted_locators) + len(claims)), 0, fee
    ) + 2 * SAFE_MIN_BOX_VALUE
    wallet_input_boxes = ergo.getInputBoxCovering(amount_list=[most_needed], sender_address=sender_address)
    selected_input_box = min(
        (input_box for input_box in wallet_input_boxes if __input_box_to_dict(input_box)["value"] >= most_needed),
        key=lambda ib: __input_box_to_dict(ib)["value"],
        default=None
    )
    if not selected_input_box:
        raise Exception(
            f"No input box available: one wallet box must hold {most_needed / 10**9} ERG "
            f"(the proof boxes, {LOCKED_ERG_KEY} and the fee)."
        )

    external_token_value = int(sum([obj[1] for obj in objects if obj[0]]))

    if not external_token_value:
        is_self = any(obj[0] for obj in objects)
        num = len(objects) if not is_self else len(objects) - 1
        total = expected_total_reputation if not is_self else expected_total_reputation - 1
        objects = [
            (obj[0], int(total / num), obj[2]) if obj[0] else (obj[0], obj[1], obj[2])
            for obj in objects
        ]

    # Tokens, whatever the polarity: a box against holds its tokens as one for.
    total_token_value = int(sum([abs(obj[1]) for obj in objects]))
    assert expected_total_reputation == total_token_value, (
        f"The sum of the values to be spent must equal the total reputation token amount ({expected_total_reputation}) and not {total_token_value}")

    input_boxes = [selected_input_box]
    # The boxes of the proof that the transaction does not spend: the locators that stay.
    proof_input_boxes = []

    if proof_id and not validate_reputation_proof_ownership(proof_id=proof_id):
        LOGGER(f"The reputation proof ID {proof_id} is not associated with the current Ergo wallet mnemonic and will be removed.")
        proof_id = None

    if proof_id:
        try:
            # Spend the existing proof from the canonical ecosystem contract address
            # (ErgoTree v1), not a locally-recompiled ErgoTree v0 that would sit at a
            # different, ecosystem-invisible address.
            script_address = org_appkit.Address.create(REPUTATION_PROOF_ADDRESS)
            input_list = ergo.getInputBoxCovering(
                amount_list=[SAFE_MIN_BOX_VALUE],
                sender_address=script_address,
                tokenList=[[proof_id]],
                amount_tokens=[[total_token_value]],
            )
            proof_input_boxes = [
                box for box in input_list
                if (
                    isinstance(__input_box_to_dict(box), dict)
                    and 'assets' in __input_box_to_dict(box)
                    and isinstance(__input_box_to_dict(box)['assets'], list)
                    and len(__input_box_to_dict(box)['assets']) > 0
                    and __input_box_to_dict(box)['assets'][0].get('tokenId') == proof_id
                )
            ]
        except Exception as e:
            LOGGER(f"Exception submitting with the last proof_id: {str(e)}. A new one will be generated.")
            proof_id = None

    # Which locator boxes stay, which are spent, and which are written. A claim box stays.
    # Each other box of the proof is spent, and its tokens are split again.
    from src.reputation_system.contracts.ergo import claim_box

    parsed_boxes = [parsed for parsed in
                    (parse_proof_box(__input_box_to_dict(box)) for box in proof_input_boxes)
                    if parsed is not None]
    claim_ids, claim_tokens = claim_box.kept_in_proof(parsed_boxes, claims)
    claim_tokens += sum(claim.amount for claim in claims)
    locator_plan = locator.plan(
        parsed_boxes,
        wanted_locators,
        _owner_proposition_bytes(sender_address),
        object_key(bytes.fromhex(node_public_key)),
        publish_locators,
    )
    LOGGER(f"Locators: {len(locator_plan.keep)} stay, {len(locator_plan.spend)} are replaced, "
           f"{len(locator_plan.new)} are written.")
    input_boxes.extend(
        box for box in proof_input_boxes
        if __input_box_to_dict(box).get("boxId") not in claim_ids.union(locator_plan.keep)
    )
    # The tokens of the locators and of the claims are not in the opinions about the peers.
    available = expected_total_reputation - claim_tokens - locator_plan.kept_tokens \
        - locator.LOCATOR_TOKENS * len(locator_plan.new)
    if available != total_token_value:
        if available < 1:
            raise ValueError("The proof has not enough tokens for the claims and the locators.")
        objects = locator.fit_amounts(objects, available)
        total_token_value = int(sum([abs(obj[1]) for obj in objects]))
        assert available == total_token_value, (
            f"The opinions must hold {available} tokens, not {total_token_value}")
        self_index = next((i for i, obj in enumerate(objects) if not obj[0]), 0)

    java_input_boxes = jpype.java.util.ArrayList(input_boxes)
    proof_id = proof_id or str(java_input_boxes.get(0).getId().toString())

    # The ERG in the proof's boxes that are spent. It stays in the proof (see
    # `proof_box_values`). Each box of a locator that is written holds one
    # SAFE_MIN_BOX_VALUE of it.
    proof_in = sum(int(__input_box_to_dict(box)["value"]) for box in input_boxes[1:])
    locator_values = [SAFE_MIN_BOX_VALUE] * len(locator_plan.new)
    claim_values = [SAFE_MIN_BOX_VALUE] * len(claims)
    box_values = proof_box_values(
        len(objects), self_index,
        max(0, proof_in - sum(locator_values) - sum(claim_values)), target)
    # One SAFE_MIN_BOX_VALUE is left over, for the change that AppKit adds, as before.
    value_in_nanoergs = (
        __input_box_to_dict(selected_input_box)["value"]
        - wallet_need(box_values + locator_values + claim_values, proof_in, fee)
        - SAFE_MIN_BOX_VALUE
    )
    assert value_in_nanoergs >= SAFE_MIN_BOX_VALUE, (
        f"Value in nanoergs ({value_in_nanoergs}) must be greater than SAFE_MIN_BOX_VALUE ({SAFE_MIN_BOX_VALUE})")
    value_in_ergs = value_in_nanoergs / 10**9

    outputs = []

    # An opinion is about a node, and a node *is* its public key (issue #236), so R5
    # carries the target's key. It used to carry a reputation proof's token id, which
    # made every opinion an opinion about one of that node's proofs rather than about
    # the node -- a single key can hold several proofs, and minting a fresh one shed
    # the accumulated on-chain reputation (issue #281).
    #
    # R5 and R7 name different things, and only R5 is free to. R7 is the contract's
    # spending clause, so it holds this wallet's propositionBytes and could hold
    # nothing else; R5 is plain Coll[Byte], which is what lets an opinion be addressed
    # to a node's identity whatever cryptography that identity is in. The tokens
    # that no peer gets go in a reserve box: its R5 is the proof token id, not a key.
    # R5 of an opinion holds the bytes of the key, as the type ``celaut-node`` gives them.
    #
    # The content of an opinion of the type ``celaut-node`` is empty: R9 has no Peer.
    for index, obj in enumerate(objects):
        self_info = not obj[0]
        proof_box = __build_proof_box(
            ergo=ergo,
            proof_id=proof_id,
            sender_address=sender_address,
            assigned_object=ProofObject(
                type=opinion_types.CELAUT_NODE,
                # No peer gets these tokens: the box is the reserve of the proof, a box
                # whose R5 is the proof token id. It is not an opinion about the node.
                value=proof_id if self_info else obj[0]
            ),
            token_amount=int(obj[1]),
            content=b"" if self_info else (obj[2] or b""),
            value=box_values[index],
        )
        outputs.append(proof_box)

    # The locators: the object is the key of this node, and the content is one address.
    for content in locator_plan.new:
        outputs.append(__build_proof_box(
            ergo=ergo,
            proof_id=proof_id,
            sender_address=sender_address,
            assigned_object=ProofObject(type=opinion_types.CELAUT_NODE_LOCATOR, value=node_public_key),
            token_amount=locator.LOCATOR_TOKENS,
            content=content,
            value=SAFE_MIN_BOX_VALUE,
        ))

    # The claims: the object is the digest of the Signed, and there is no content.
    for claim, value in zip(claims, claim_values):
        outputs.append(__build_proof_box(
            ergo=ergo,
            proof_id=proof_id,
            sender_address=sender_address,
            assigned_object=ProofObject(type=claim.type_name, value=claim.digest),
            token_amount=claim.amount if claim.positive else -claim.amount,
            value=value,
        ))

    output_boxes = ergo.buildOutBox(receiver_wallet_addresses=[sender_address.toString()], amount_list=[value_in_ergs])
    outputs.extend(output_boxes)

    # No data input: the contract has no type box to check.
    unsigned_tx = ergo.buildUnsignedTransaction(
        input_box=java_input_boxes,
        outBox=outputs,
        fee=fee / 10**9,
        sender_address=sender_address,
    )

    mnemonic = ergo.getMnemonic(wallet_mnemonic=wallet_mnemonic, mnemonic_password=None)
    signed_tx = ergo.signTransaction(unsigned_tx, mnemonic[0], prover_index=0)
    tx_id = ergo.txId(signed_tx)

    if env_manager.get('ledgers.ergo.reputation.REPUTATION_PROOF_ID') != proof_id:
        LOGGER(f"Store reputation proof id {proof_id} on config file.")
        env_manager.set("ledgers.ergo.reputation.REPUTATION_PROOF_ID", proof_id)

    return tx_id


def submit_reputation_proof(objects: List[Tuple[Optional[str], int, Optional[bytes]]],
                            claims: Sequence = ()) -> bool:
    """Write the opinions ``objects`` as the boxes of the proof, in one transaction.

    Each item is ``(peer_id, amount, content)``; ``peer_id`` None is this node, and the
    content is empty (the type ``celaut-node``). A box with a content that does not fit in
    mode inline is not written (:class:`ContentNeedsModeId`): the call returns False.

    The transaction also keeps the locators of this node (``celaut-node-locator``, issue
    #732), one box for each global address of its gateway, if
    ``general_flags.SUBMIT_NETWORK_ADDRESS_TO_REPUTATION_PROOF`` is true. A box that holds an
    address that did not change is not spent. The tokens of the locators (one for each) are
    taken from the opinions about the peers.

    A claim box of the proof is not spent, and its tokens are not split again. ``claims``
    (``claim_box.Claim``) are more claim boxes to write. Their tokens come out of the
    opinions about the peers, or out of the node box when there is no peer.
    """
    try:
        from src.payment_system.contracts.ergo.interface import get_amount_by_addr

        proof_id = env_manager.get('ledgers.ergo.reputation.REPUTATION_PROOF_ID')
        mnemonic = env_manager.get('ledgers.ergo.WALLET_MNEMONIC') or env_manager.get('WALLET_MNEMONIC')
        node_url = ERGO_NODE_URL()

        problem = ergo_node_url_problem(node_url)
        if problem:
            LOGGER(problem)
            return False

        if not mnemonic:
            LOGGER("Missing configuration: ledgers.ergo.WALLET_MNEMONIC")
            return False

        if get_amount_by_addr(mnemonic=mnemonic) <= DEFAULT_FEE:
            LOGGER("There are not enough nanoErgs to upload the reputation proof to the network.")
            return False

        LOGGER(f"Submitting reputation proof with {len(objects)} objects.")
        tx_id = __create_reputation_proof_tx(
            node_url=node_url,
            wallet_mnemonic=mnemonic,
            proof_id=proof_id,
            objects=objects,
            claims=claims,
        )
        LOGGER(f"Submitted tx -> {tx_id}")
        return tx_id is not None
    except Exception as e:
        LOGGER(f"Exception submitting reputation proof: {str(e)}")
        return False
