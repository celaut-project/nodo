"""No new code loads a descriptor whole in memory.

A document of a descriptor can be many megabytes. The rule is that it stays on disk: read it
in pieces (``descriptor_file.catalog_view().streamed()``, ``descriptor_store.lazy_bibliography``,
``signed.wrap_blocks``, ``received_signed.receive``, a service outline).

``FULL_LOADS`` lists the calls of ``src`` that still load whole. Do not add an entry. When you
remove a call, remove its entry too.
"""
import ast
import collections
import os

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")

# Nothing in ``src`` calls these.
FORBIDDEN = {"load_service_from_disk", "read_service_from_disk"}

# These load the documents of their message, or of the row that they read.
COUNTED = FORBIDDEN | {"message_bibliography", "expand", "_expand", "wrap", "message"}

FULL_LOADS = {
    ("commands/invite.py", "message"): 1,
    ("commands/statement.py", "expand"): 1,
    # What stays needs the whole message in memory in its caller:
    # - descendant_receipt, the kept pages (_expand_page) and get_fault_evidence: the
    #   caller puts the message in a FaultEvidence, which holds its Signed messages.
    # - get_start_ref, get_offchain_proof (GetReputationProofs) and _chat_signature: the
    #   message is sent from memory.
    ("database/sql_connection.py", "_expand"): 6,
    ("database/sql_connection.py", "expand"): 1,
    ("gateway/client_pow.py", "message_bibliography"): 1,
    ("gateway/iterables/resource_availability_iterable.py", "message_bibliography"): 1,
    ("gateway/launcher/delegate_execution/delegate_execution.py", "message_bibliography"): 1,
    ("gateway/launcher/local_execution/local_execution.py", "message_bibliography"): 1,
    ("identity/signed.py", "message_bibliography"): 1,
    ("manager/balance_statement.py", "wrap"): 1,
    ("manager/chat.py", "wrap"): 1,
    ("manager/manager.py", "message_bibliography"): 1,
    ("manager/networks.py", "message_bibliography"): 1,
    ("packers/service_json.py", "message_bibliography"): 1,
    ("payment_system/payment_process.py", "message_bibliography"): 1,
    ("tunneling/rpc_tunnel.py", "message_bibliography"): 1,
    ("utils/bee_client.py", "message_bibliography"): 3,
    ("utils/cost_functions/signed_offer.py", "wrap"): 1,
    ("utils/descriptor_blocks.py", "message"): 1,
    ("utils/descriptor_blocks.py", "message_bibliography"): 1,
    ("utils/descriptor_store.py", "expand"): 1,
    ("utils/descriptor_store.py", "message"): 1,
    ("utils/shared_filesystems.py", "message_bibliography"): 1,
    ("utils/tools/recursion_guard.py", "message_bibliography"): 1,
    ("virtualizers/microvm/rootfs.py", "message_bibliography"): 1,
}


def _name(call: ast.Call):
    """The name of ``call`` if it is one of ``COUNTED``, else None."""
    func = call.func
    name = getattr(func, "attr", getattr(func, "id", None))
    if name not in COUNTED:
        return None
    receiver = getattr(getattr(func, "value", None), "id", None)
    if name == "wrap" and receiver not in ("signed", "signed_mod"):
        return None
    if name == "message" and (receiver is None or call.args or call.keywords):
        return None
    # With ``documents=False`` no document is read.
    if any(k.arg == "documents" and getattr(k.value, "value", None) is False
           for k in call.keywords):
        return None
    return name


def _calls():
    found = collections.Counter()
    for folder, _, names in os.walk(SRC):
        for file in names:
            if not file.endswith(".py"):
                continue
            path = os.path.join(folder, file)
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), path)
            rel = os.path.relpath(path, SRC).replace(os.sep, "/")
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and _name(node):
                    found[(rel, _name(node))] += 1
    return dict(found)


def test_no_call_loads_a_descriptor_whole_except_the_listed_ones():
    assert _calls() == FULL_LOADS


def test_the_forbidden_loaders_are_not_listed():
    assert not [key for key in FULL_LOADS if key[1] in FORBIDDEN]
