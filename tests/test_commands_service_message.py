"""``nodo inspect <service> --message --json``: the message, its bibliography and the verdict.

These tests pin the rules of issue #701: the message has the names of the proto and holds
no content of the filesystem, each descriptor has a state for this node, the bibliography
says what is missing, and the verdict comes from the checks that the node makes.

A descriptor has no id on the wire. The id in the document is the id of the file of the
contract that has an equal formal. The bibliography of a service has the descriptors that its
formals reference by index: a reference with no entry, a cycle, or an id left in a text part
make it not self-contained.

The tests of the descriptors and of the bibliography replace the document of ``nodo offer``
and the verdict with stubs: they read only what ``service_message`` does with the
descriptors. The tests of the verdict call ``policies.check_list`` and the other checks of the
node.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from src.utils.arch_guard import normalize_arch_tag
from tests import architecture_helper

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.commands import inspect_service, offer, service_message
    from src.gateway import utils as gateway
    from src.utils import descriptor_file, policies
    from src.utils.cost_functions import architecture_resources as resources
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

AMD64 = ["linux/amd64", "amd64", "x86_64"]
ARM64 = ["linux/arm64", "arm64"]


def _offer_document():
    with mock.patch.object(gateway, "_local_payment_contracts", lambda: []):
        return offer.build(now=1764579240, sign=False)


def _policy(name, value):
    """A policy of a setting of the contract, in catalog form: the descriptor is the file."""
    policy = celaut_pb2.Policy(value=value)
    policy.descriptor.CopyFrom(descriptor_file.load_message(policies._SETTING_FILES[name]))
    return policy


def _text_policy(text):
    """A policy whose formal is one text part."""
    policy = celaut_pb2.Policy()
    policy.descriptor.formal.add().text = text
    return policy


def _service(*, slot_policies=(), init_policies=(), bibliography=None, architecture=AMD64):
    """A service. ``bibliography`` is a list of entries, written as they are. If it is
    ``None``, the service gets the bibliography that nodo writes for its descriptors: the
    descriptors of the places are in catalog form, and the references of the places change."""
    service = celaut_pb2.Service()
    if architecture:
        architecture_helper.set_architecture(service.container, normalize_arch_tag(architecture[0]))
    slot = service.api.slot.add(port=8332)
    for policy in slot_policies:
        slot.policies.add().CopyFrom(policy)
    for policy in init_policies:
        service.container.init.policies.add().CopyFrom(policy)
    if bibliography is None:
        bibliography = descriptor_file.message_bibliography([service])
    for entry in bibliography:
        service.bibliography.add().CopyFrom(entry)
    return service


def _stub_offer_document(*policy_list):
    """The document of ``nodo offer`` for a node that uses these policies."""
    return {
        "announcement": {"fields": {}},
        "services": {"settings": [
            {"id": offer._id(p.descriptor), "code": "src/utils/policies.py:parse"}
            for p in policy_list]},
    }


def _message(service, service_id="3f9a1c", *, verdict=False, used=()):
    """The document. The document of the offer is a stub that holds ``used`` (policies). With
    ``verdict`` false, the verdict is a stub too: the test reads the descriptors only."""
    with mock.patch.object(resources, "served_architectures", lambda: [AMD64]), \
            mock.patch.object(resources, "executes_locally", lambda: True), \
            mock.patch.object(resources, "announced_resources", lambda: []):
        if verdict:
            return service_message.build(
                service_id, service, offer_document=_stub_offer_document(*used))
        with mock.patch.object(service_message, "verdict",
                               lambda s: {"runs": True, "reasons": [], "checks": []}):
            return service_message.build(
                service_id, service, offer_document=_stub_offer_document(*used))


def _id(policy):
    return offer._id(policy.descriptor)


@unittest.skipIf(IMPORT_ERROR is not None, f"environment cannot import the node: {IMPORT_ERROR}")
class MessageTests(unittest.TestCase):
    def test_the_message_has_the_names_of_the_proto(self):
        document = _message(_service(slot_policies=[_policy("wake", b"on_tunnel")]))
        self.assertEqual(document["schema"], 1)
        self.assertEqual(document["message"]["api"]["slot"][0]["port"], 8332)
        self.assertEqual(
            document["message"]["api"]["slot"][0]["policies"][0]["value"], "on_tunnel")

    def test_a_formal_is_written_as_its_parts(self):
        document = _message(_service(slot_policies=[_policy("wake", b"on_tunnel")]))
        formal = document["message"]["api"]["slot"][0]["policies"][0]["descriptor"]["formal"]
        kinds = [next(iter(part)) for part in formal]
        self.assertIn("text", kinds)
        self.assertIn("ref", kinds)
        # A text is text for a person. A reference is its index into the bibliography.
        self.assertIsInstance(next(p["text"] for p in formal if "text" in p), str)
        size = len(document["message"]["bibliography"])
        self.assertTrue(all(p["ref"] < size for p in formal if "ref" in p))

    def test_a_large_text_part_is_written_as_its_size_and_hash(self):
        service = _service(architecture=None)
        big = service.bibliography.add()
        big.formal.add().text = b"x" * (service_message.MAX_TEXT_BYTES + 1)
        text = _message(service)["message"]["bibliography"][0]["formal"][0]["text"]
        self.assertEqual(text["size_bytes"], service_message.MAX_TEXT_BYTES + 1)
        self.assertIn("sha256", text)

    def test_the_content_of_the_filesystem_is_never_written(self):
        service = _service()
        service.container.filesystem = b"SECRET-CONTENT" * 10
        text = json.dumps(_message(service))
        self.assertNotIn("SECRET-CONTENT", text)
        self.assertEqual(
            _message(service)["message"]["container"]["filesystem"]["size_bytes"], 140)

    def test_a_service_with_no_descriptor_is_self_contained(self):
        document = _message(_service(architecture=None))
        self.assertEqual(document["descriptors"], [])
        self.assertTrue(document["bibliography"]["self_contained"])

    def test_each_policy_has_an_id_and_a_state_for_this_node(self):
        policy = _policy("wake", b"on_tunnel")
        document = _message(_service(slot_policies=[policy]), used=[policy])
        (entry,) = [e for e in document["descriptors"] if e["path"] != "container.architecture"]
        self.assertEqual(entry["path"], "api.slot[0].policies[0]")
        self.assertEqual(entry["kind"], "Policy")
        # The id is the id of the file that the descriptor equals, behind the bibliography.
        self.assertEqual(entry["id"], _id(policy))
        self.assertEqual(entry["id"], descriptor_file.formal_id(
            descriptor_file.read(f"{descriptor_file.ROOT}/{policies._SETTING_FILES['wake']}").formal))
        self.assertEqual(entry["node"]["state"], "used")
        self.assertIn("src/utils/policies.py", entry["node"]["code"])

    def test_the_id_does_not_depend_on_the_order_of_the_bibliography(self):
        policy = _policy("wake", b"on_tunnel")
        service = _service(slot_policies=[policy])
        size = len(service.bibliography)
        self.assertGreater(size, 1)
        where = {old: size - 1 - old for old in range(size)}
        entries = []
        for entry in reversed(list(service.bibliography)):
            for part in entry.formal:
                if part.WhichOneof("part") == "ref":
                    part.ref = where[part.ref]
            entries.append(entry)
        place = service.api.slot[0].policies[0].descriptor
        for part in place.formal:
            if part.WhichOneof("part") == "ref":
                part.ref = where[part.ref]
        entries = [celaut_pb2.Descriptor.FromString(e.SerializeToString()) for e in entries]
        shuffled = _service(slot_policies=[], bibliography=entries, architecture=None)
        shuffled.api.slot[0].policies.add().CopyFrom(service.api.slot[0].policies[0])
        document = _message(shuffled)
        (entry,) = document["descriptors"]
        self.assertEqual(entry["id"], _id(policy))
        self.assertTrue(document["bibliography"]["self_contained"], document["bibliography"])

    def test_a_file_that_no_code_uses_is_unused_and_a_made_up_formal_is_unknown(self):
        fid, rel = next(iter(offer._files().items()))
        unused = {"id": fid, "file": rel}
        document = _message(_service(slot_policies=[_text_policy(b"class=setting\nname=made-up")]))
        slot = [e for e in document["descriptors"] if e["path"].startswith("api.")][0]
        self.assertEqual(slot["node"]["state"], "unknown")
        self.assertEqual(slot["node"]["reason"], "no file of the contract has this id")
        states = service_message._node_state(unused["id"], {}, {unused["id"]: unused["file"]})
        self.assertEqual(states["state"], "unused")

    def test_a_formal_with_no_part_is_unknown_and_empty(self):
        policy = celaut_pb2.Policy(value=b"on")
        policy.descriptor.tags.append("wake")
        document = _message(_service(slot_policies=[policy]))
        slot = [e for e in document["descriptors"] if e["path"].startswith("api.")][0]
        self.assertEqual(slot["id"], service_message.EMPTY_ID())
        self.assertEqual(slot["node"]["reason"], "the formal is empty")

    def test_a_formal_that_names_an_id_in_its_text_is_missing(self):
        named = "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:" + "ab" * 32
        policy = _policy("wake", b"never")
        # An id left in a text part: the writer did not make it a reference.
        policy.descriptor.formal.add().text = f"\nnote={named}".encode()
        document = _message(_service(slot_policies=[policy]))
        bibliography = document["bibliography"]
        self.assertFalse(bibliography["self_contained"])
        self.assertEqual([m["id"] for m in bibliography["missing"]], [named])
        self.assertEqual(bibliography["missing"][0]["named_by"], ["api.slot[0].policies[0]"])
        self.assertIsNone(bibliography["missing"][0]["file"])

    def test_a_reference_with_no_entry_is_missing(self):
        service = _service(slot_policies=[_policy("wake", b"never")], architecture=None)
        size = len(service.bibliography)
        service.api.slot[0].policies[0].descriptor.formal.add().ref = size + 3
        document = _message(service)
        bibliography = document["bibliography"]
        self.assertFalse(bibliography["self_contained"])
        self.assertEqual([m["ref"] for m in bibliography["missing"]], [size + 3])
        self.assertEqual(bibliography["missing"][0]["named_by"], ["api.slot[0].policies[0]"])
        self.assertIn("bibliography has", bibliography["problem"])
        # The document is still made: the id is the one of the text parts.
        self.assertEqual(len(document["descriptors"]), 1)

    def test_a_cycle_in_the_bibliography_is_a_problem(self):
        service = _service(slot_policies=[_policy("wake", b"never")])
        service.bibliography[0].formal.add().ref = 0
        document = _message(service)
        self.assertFalse(document["bibliography"]["self_contained"])
        self.assertIn("cycle", document["bibliography"]["problem"])

    def test_a_formal_not_in_normal_form_is_a_problem(self):
        service = _service(slot_policies=[_policy("wake", b"never")])
        service.bibliography.add().formal.add().text = b""
        document = _message(service)
        self.assertFalse(document["bibliography"]["self_contained"])
        self.assertIn("empty", document["bibliography"]["problem"])

    def test_an_entry_that_nobody_names_has_no_name_and_an_entry_that_is_named_has_one(self):
        wake = _policy("wake", b"never")
        holder = _service(slot_policies=[wake], bibliography=[], architecture=None)
        holder.container.architecture.CopyFrom(
            descriptor_file.load_message("architectures/linux-amd64.descriptor"))
        entries = descriptor_file.message_bibliography([holder])
        # The place of the architecture goes: what only it named has no name now.
        holder.container.ClearField("architecture")
        holder.bibliography.extend(entries)
        document = _message(holder)
        named = [e for e in document["bibliography"]["entries"] if e["named_by"]]
        loose = [e for e in document["bibliography"]["entries"] if not e["named_by"]]
        self.assertTrue(loose)
        self.assertTrue(any("api.slot[0].policies[0]" in e["named_by"] for e in named))
        for entry in loose:
            self.assertNotIn(f"bibliography[{entry['index']}]", entry["named_by"])

    def test_the_bibliography_that_nodo_writes_is_self_contained(self):
        service = _service(slot_policies=[_policy("wake", b"never")])
        service.container.architecture.CopyFrom(
            descriptor_file.load_message("architectures/linux-amd64.descriptor"))
        del service.bibliography[:]
        service.bibliography.extend(descriptor_file.message_bibliography([service]))
        document = _message(service)
        self.assertTrue(document["bibliography"]["self_contained"], document["bibliography"])
        self.assertEqual(document["bibliography"]["missing"], [])
        self.assertIsNone(document["bibliography"]["problem"])
        self.assertTrue(all(e["named_by"] for e in document["bibliography"]["entries"]))

    def test_the_document_is_json(self):
        json.dumps(_message(_service(slot_policies=[_policy("wake", b"never")])))


@unittest.skipIf(IMPORT_ERROR is not None, f"environment cannot import the node: {IMPORT_ERROR}")
class VerdictTests(unittest.TestCase):
    """The verdict calls the checks that the node makes when it admits a service."""

    def test_a_service_that_the_node_accepts_runs(self):
        document = _message(_service(slot_policies=[_policy("wake", b"never")]), verdict=True)
        self.assertTrue(document["verdict"]["runs"], document["verdict"])
        self.assertEqual(document["verdict"]["reasons"], [])

    def test_a_policy_that_the_node_does_not_know_is_one_reason_with_its_path(self):
        unknown = _text_policy(b"class=setting\nname=made-up")
        document = _message(_service(init_policies=[unknown]), verdict=True)
        verdict = document["verdict"]
        self.assertFalse(verdict["runs"])
        self.assertEqual(len(verdict["reasons"]), 1)
        self.assertEqual(verdict["reasons"][0]["path"], "container.init.policies[0]")
        self.assertIn("does not know this setting", verdict["reasons"][0]["message"])
        self.assertEqual(verdict["reasons"][0]["descriptor_id"], _id(unknown))

    def test_a_setting_in_the_wrong_place_is_refused_with_the_node_message(self):
        document = _message(_service(init_policies=[_policy("wake", b"never")]), verdict=True)
        (reason,) = document["verdict"]["reasons"]
        self.assertIn("not valid in this place", reason["message"])

    def test_an_architecture_that_the_node_does_not_run_is_a_reason(self):
        document = _message(_service(architecture=ARM64), verdict=True)
        (reason,) = document["verdict"]["reasons"]
        self.assertEqual(reason["path"], "container.architecture")
        self.assertIn("does not run linux/arm64", reason["message"])

    def test_a_policy_with_no_formal_is_refused_as_an_unknown_setting(self):
        old = celaut_pb2.Policy(value=b"on")
        old.descriptor.tags.append("wake")
        document = _message(_service(slot_policies=[old]), verdict=True)
        self.assertNotIn("format", document)
        self.assertNotIn("old_format", document)
        self.assertFalse(document["verdict"]["runs"], document["verdict"])
        self.assertEqual(document["message"]["api"]["slot"][0]["port"], 8332)


@unittest.skipIf(IMPORT_ERROR is not None, f"environment cannot import the node: {IMPORT_ERROR}")
class CommandTests(unittest.TestCase):
    def _run(self, argv):
        out = io.StringIO()
        with redirect_stdout(out):
            ok = inspect_service.inspect_command(argv)
        return ok, out.getvalue()

    def test_message_needs_json_and_one_service(self):
        for argv in (["abc", "--message"], ["abc", "env", "--message", "--json"]):
            ok, text = self._run(argv)
            self.assertFalse(ok)
            self.assertIn("--message --json", text)

    def test_message_json_is_the_document_of_the_service(self):
        service = _service()
        with mock.patch.object(inspect_service, "get_id", lambda s: "abc"), \
                mock.patch.object(inspect_service, "read_metadata_from_disk", lambda service_hash: object()), \
                mock.patch.object(inspect_service, "load_service_from_disk", lambda service_hash: service), \
                mock.patch.object(offer, "build", lambda **kw: _stub_offer_document()), \
                mock.patch.object(service_message, "verdict",
                                  lambda s: {"runs": True, "reasons": [], "checks": []}):
            ok, text = self._run(["abc", "--message", "--json"])
        self.assertTrue(ok)
        self.assertEqual(json.loads(text.strip().splitlines()[-1])["service_id"], "abc")

    def test_the_report_of_json_does_not_change(self):
        self.assertNotIn("--message", inspect_service.USAGE.split("\n")[0])


if __name__ == "__main__":
    unittest.main()
