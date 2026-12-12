"""``nodo inspect <service> --message --json``: the message, its bibliography and the verdict.

These tests pin the rules of issue #701: the message has the names of the proto and holds
no content of the filesystem, each descriptor has a state for this node, the bibliography
says what is missing, and the verdict comes from the checks that the node makes.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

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


def _offer_document():
    with mock.patch.object(gateway, "_local_payment_contracts", lambda: []):
        return offer.build(now=1764579240, sign=False)


def _service(*, slot_policies=(), init_policies=(), bibliography=(), architecture=AMD64):
    service = celaut_pb2.Service()
    if architecture:
        service.container.architecture.tags.extend(architecture)
    slot = service.api.slot.add(port=8332)
    for policy in slot_policies:
        slot.policies.add().CopyFrom(policy)
    for policy in init_policies:
        service.container.init.policies.add().CopyFrom(policy)
    for entry in bibliography:
        service.bibliography.add().CopyFrom(entry)
    return service


def _message(service, service_id="3f9a1c"):
    with mock.patch.object(resources, "served_architectures", lambda: [AMD64]), \
            mock.patch.object(resources, "executes_locally", lambda: True), \
            mock.patch.object(resources, "announced_resources", lambda: []):
        return service_message.build(service_id, service, offer_document=_offer_document())


def _id(policy):
    return descriptor_file.formal_id(bytes(policy.descriptor.formal))


@unittest.skipIf(IMPORT_ERROR is not None, f"environment cannot import the node: {IMPORT_ERROR}")
class MessageTests(unittest.TestCase):
    def test_the_message_has_the_names_of_the_proto(self):
        document = _message(_service(slot_policies=[policies.make("wake", b"on_tunnel")]))
        self.assertEqual(document["schema"], 1)
        self.assertEqual(document["message"]["api"]["slot"][0]["port"], 8332)
        self.assertEqual(
            document["message"]["api"]["slot"][0]["policies"][0]["value"], "on_tunnel")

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
        policy = policies.make("wake", b"on_tunnel")
        document = _message(_service(slot_policies=[policy]))
        (entry,) = [e for e in document["descriptors"] if e["path"] != "container.architecture"]
        self.assertEqual(entry["path"], "api.slot[0].policies[0]")
        self.assertEqual(entry["kind"], "Policy")
        self.assertEqual(entry["id"], _id(policy))
        self.assertEqual(entry["node"]["state"], "used")
        self.assertIn("src/utils/policies.py", entry["node"]["code"])

    def test_a_file_that_no_code_uses_is_unused_and_a_made_up_formal_is_unknown(self):
        unused = next(e for e in _offer_document()["unused"])
        made_up = celaut_pb2.Policy()
        made_up.descriptor.formal = b"class=setting\nname=made-up"
        document = _message(_service(slot_policies=[made_up]))
        slot = [e for e in document["descriptors"] if e["path"].startswith("api.")][0]
        self.assertEqual(slot["node"]["state"], "unknown")
        self.assertEqual(slot["node"]["reason"], "no file of the contract has this id")
        states = service_message._node_state(unused["id"], {}, {unused["id"]: unused["file"]})
        self.assertEqual(states["state"], "unused")

    def test_a_service_that_the_node_accepts_runs(self):
        document = _message(_service(slot_policies=[policies.make("wake", b"never")]))
        self.assertTrue(document["verdict"]["runs"], document["verdict"])
        self.assertEqual(document["verdict"]["reasons"], [])

    def test_a_policy_that_the_node_does_not_know_is_one_reason_with_its_path(self):
        unknown = celaut_pb2.Policy()
        unknown.descriptor.formal = b"class=setting\nname=made-up"
        document = _message(_service(init_policies=[unknown]))
        verdict = document["verdict"]
        self.assertFalse(verdict["runs"])
        self.assertEqual(len(verdict["reasons"]), 1)
        self.assertEqual(verdict["reasons"][0]["path"], "container.init.policies[0]")
        self.assertIn("does not know this setting", verdict["reasons"][0]["message"])
        self.assertEqual(verdict["reasons"][0]["descriptor_id"], _id(unknown))

    def test_a_setting_in_the_wrong_place_is_refused_with_the_node_message(self):
        document = _message(_service(init_policies=[policies.make("wake", b"never")]))
        (reason,) = document["verdict"]["reasons"]
        self.assertIn("not valid in this place", reason["message"])

    def test_an_architecture_that_the_node_does_not_run_is_a_reason(self):
        document = _message(_service(architecture=["linux/arm64", "arm64"]))
        (reason,) = document["verdict"]["reasons"]
        self.assertEqual(reason["path"], "container.architecture")
        self.assertIn("does not run linux/arm64", reason["message"])

    def test_a_formal_that_names_an_id_with_no_entry_is_missing(self):
        wake = policies.make("wake", b"never")
        named = "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:" + "ab" * 32
        policy = celaut_pb2.Policy()
        policy.CopyFrom(wake)
        policy.descriptor.formal += f"\nnote={named}".encode()
        # The formal names its class descriptor too: the bibliography holds it.
        setting = descriptor_file.load_message("classes/setting.descriptor")
        document = _message(_service(slot_policies=[policy], bibliography=[setting]))
        bibliography = document["bibliography"]
        self.assertFalse(bibliography["self_contained"])
        self.assertEqual([m["id"] for m in bibliography["missing"]], [named])
        self.assertEqual(bibliography["missing"][0]["named_by"], ["api.slot[0].policies[0]"])
        self.assertIsNone(bibliography["missing"][0]["file"])

    def test_an_entry_that_nobody_names_has_no_name_and_an_entry_that_is_named_has_one(self):
        wake = policies.make("wake", b"never")
        loose = descriptor_file.load_message("architectures/linux-amd64.descriptor")
        # The formal of wake names its class descriptor: the bibliography holds it.
        setting = descriptor_file.load_message("classes/setting.descriptor")
        document = _message(_service(
            slot_policies=[wake], bibliography=[loose, wake.descriptor, setting], architecture=None))
        entries = {e["id"]: e for e in document["bibliography"]["entries"]}
        self.assertEqual(entries[_id(wake)]["named_by"], ["api.slot[0].policies[0]"])
        loose_id = descriptor_file.formal_id(bytes(loose.formal))
        self.assertEqual(entries[loose_id]["named_by"], [])
        # The entry of the architecture names concepts that this bibliography does not hold.
        self.assertFalse(document["bibliography"]["self_contained"])
        self.assertTrue(all(m["named_by"] == [f"bibliography[{entries[loose_id]['index']}]"]
                            for m in document["bibliography"]["missing"]))
        self.assertEqual(document["descriptors"][0]["in_bibliography"], entries[_id(wake)]["index"])

    def test_the_bibliography_that_nodo_writes_is_self_contained(self):
        service = _service(slot_policies=[policies.make("wake", b"never")])
        service.container.architecture.CopyFrom(
            descriptor_file.load_message("architectures/linux-amd64.descriptor"))
        for entry in descriptor_file.message_bibliography([service]):
            service.bibliography.add().CopyFrom(entry)
        document = _message(service)
        self.assertTrue(document["bibliography"]["self_contained"], document["bibliography"]["missing"])
        self.assertEqual(document["bibliography"]["missing"], [])
        self.assertTrue(all(e["named_by"] for e in document["bibliography"]["entries"]))

    def test_a_policy_with_no_formal_is_refused_as_an_unknown_setting(self):
        old = celaut_pb2.Policy(value=b"on")
        old.descriptor.tags.append("wake")
        document = _message(_service(slot_policies=[old]))
        self.assertNotIn("format", document)
        self.assertNotIn("old_format", document)
        self.assertFalse(document["verdict"]["runs"], document["verdict"])
        self.assertEqual(document["message"]["api"]["slot"][0]["port"], 8332)

    def test_the_document_is_json(self):
        json.dumps(_message(_service(slot_policies=[policies.make("wake", b"never")])))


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
                mock.patch.object(offer, "build", lambda **kw: _offer_document()):
            ok, text = self._run(["abc", "--message", "--json"])
        self.assertTrue(ok)
        self.assertEqual(json.loads(text.strip().splitlines()[-1])["service_id"], "abc")

    def test_the_report_of_json_does_not_change(self):
        self.assertNotIn("--message", inspect_service.USAGE.split("\n")[0])


if __name__ == "__main__":
    unittest.main()
