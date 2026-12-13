"""``nodo offer``: the descriptors that the code uses, and the files that it does not.

The command has no list of its own: it reads the registries of the code
(``policies.known_settings``, ``gateway.utils.ANNOUNCED_BY``, ``ledger_descriptors``) and the
``Peer`` that the gateway builds. These tests pin the rules of issue #700: every id in the
document is a file of the contract or is in ``unknown``, no id is used and unused, and the
document holds no secret.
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
    from src.commands import offer
    from src.gateway import utils as gateway
    from src.utils import descriptor_file, ledger_descriptors, policies
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _used_ids(document):
    """Every id that the document says the code uses."""
    ids = set()
    for entries in document["announcement"]["fields"].values():
        for entry in entries:
            ids.add(entry["id"])
            if "ledger_id" in entry:
                ids.add(entry["ledger_id"])
            for quantity in entry["value"].get("quantities", []) if isinstance(entry["value"], dict) else []:
                ids.add(quantity["id"])
            for fact in entry["value"].get("facts", []) if isinstance(entry["value"], dict) else []:
                ids.add(fact["id"])
    for entries in document["services"].values():
        ids.update(entry["id"] for entry in entries)
    return ids


def _bitcoin_contract():
    """A payment contract of this node, as ``_local_payment_contracts`` returns it."""
    rate = celaut_pb2.ContractRate()
    rate.contract.ledger.CopyFrom(ledger_descriptors.bitcoin_payment_ledger())
    rate.contract.protocol.CopyFrom(ledger_descriptors.bitcoin_payment_protocol())
    rate.mu_per_unit.n = "1000"
    return rate


def _document(contracts=None):
    """The document, with the payment contracts that a test gives (no database needed)."""
    if contracts is None:
        contracts = []
    # The registry holds the real function, so the place of the code is still its own.
    with mock.patch.object(gateway, "_local_payment_contracts", lambda: contracts):
        return offer.build(now=1764579240)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = _document([_bitcoin_contract()])
        cls.files = {
            descriptor_file.formal_id(descriptor_file.read(f"{descriptor_file.ROOT}/{rel}").formal): rel
            for rel in descriptor_file.files()
        }

    def test_it_is_schema_one(self):
        self.assertEqual(self.document["schema"], 1)
        self.assertEqual(self.document["generated_at"], 1764579240)
        self.assertEqual(
            set(self.document), {"schema", "generated_at", "announcement", "services", "unused", "unknown"}
        )

    def test_every_used_id_is_a_file_or_is_unknown(self):
        unknown = {entry["id"] for entry in self.document["unknown"]}
        for fid in _used_ids(self.document):
            self.assertTrue(fid in self.files or fid in unknown, fid)
        self.assertTrue(unknown <= _used_ids(self.document))

    def test_no_id_is_used_and_unused(self):
        unused = {entry["id"] for entry in self.document["unused"]}
        self.assertFalse(unused & _used_ids(self.document))

    def test_unused_is_every_file_that_is_not_used(self):
        used = _used_ids(self.document)
        expected = {fid for fid in self.files if fid not in used}
        self.assertEqual({entry["id"] for entry in self.document["unused"]}, expected)
        for entry in self.document["unused"]:
            self.assertEqual(self.files[entry["id"]], entry["file"])

    def test_the_settings_are_the_settings_of_the_registry(self):
        listed = self.document["services"]["settings"]
        self.assertEqual(
            sorted(entry["name"] for entry in listed),
            sorted(setting.name for setting in policies.known_settings()),
        )
        for entry in listed:
            self.assertIn(entry["id"], self.files)
            self.assertTrue(entry["code"].startswith("src/utils/policies.py:"), entry["code"])
        access = next(e for e in listed if e["name"] == "access")
        self.assertEqual(access["values"], list(policies.ACCESS_SLOT_VALUES))
        self.assertEqual(access["default"], policies.ACCESS_ANY)

    def test_a_payment_contract_is_reported_with_its_protocol_and_ledger(self):
        entries = self.document["announcement"]["fields"]["payment_contracts"]
        self.assertEqual(len(entries), 1)
        protocol = ledger_descriptors.bitcoin_payment_protocol()
        ledger = ledger_descriptors.bitcoin_payment_ledger()
        self.assertEqual(entries[0]["id"], offer._id(protocol))
        self.assertEqual(entries[0]["ledger_id"], offer._id(ledger))
        self.assertEqual(entries[0]["value"]["mu_per_unit"], "1000")
        self.assertEqual(entries[0]["code"], "src/gateway/utils.py:_local_payment_contracts")
        self.assertIn(entries[0]["id"], self.files)

    def test_the_files_of_the_used_descriptors_are_not_unused(self):
        by_file = {entry["file"] for entry in self.document["unused"]}
        self.assertNotIn("contracts/payment/bitcoin-p2wpkh.descriptor", by_file)

    def test_the_bibliography_names_files_of_the_contract(self):
        # A signed Peer also holds the document of its schema, which is not a file.
        not_files = [fid for fid in self.document["announcement"]["bibliography"]
                     if fid not in self.files]
        self.assertLessEqual(len(not_files), 1)

    def test_the_document_is_json(self):
        json.dumps(self.document)

    def test_the_document_holds_no_secret(self):
        from src.identity import node_identity

        text = json.dumps(self.document)
        mnemonic = node_identity.get_identity_mnemonic()
        self.assertTrue(mnemonic)
        self.assertNotIn(mnemonic, text)
        private = node_identity._cached_keypair(mnemonic)[1]
        from cryptography.hazmat.primitives import serialization
        raw = private.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
        )
        self.assertNotIn(raw.hex(), text)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DescriptorIdTests(unittest.TestCase):
    """A descriptor has no id on the wire. The document gives the id of the file of the
    contract that has an equal formal, found by structure (the local hash), and so it does
    not depend on the order of a bibliography or on the digest of a hash type."""

    def test_the_id_of_a_file_is_found_by_structure(self):
        for rel in ("classes/setting.descriptor", "architectures/linux-amd64.descriptor",
                    "protocols/address/celaut-gateway.descriptor"):
            with self.subTest(rel):
                file = descriptor_file.read(f"{descriptor_file.ROOT}/{rel}")
                self.assertEqual(offer._id(descriptor_file.load_message(rel)),
                                 descriptor_file.formal_id(file.formal))

    def test_a_descriptor_behind_a_bibliography_has_the_id_of_its_file(self):
        rel = "architectures/linux-amd64.descriptor"
        holder = celaut_pb2.Service()
        holder.container.architecture.CopyFrom(descriptor_file.load_message(rel))
        entries = descriptor_file.message_bibliography([holder])
        file = descriptor_file.read(f"{descriptor_file.ROOT}/{rel}")
        self.assertEqual(offer._id(holder.container.architecture, entries),
                         descriptor_file.formal_id(file.formal))
        # The entries are what the place names: each one has the id of a file.
        ids = [offer._id(entry, entries) for entry in entries]
        self.assertTrue(ids)
        self.assertTrue(all(fid in offer._files() for fid in ids))

    def test_a_descriptor_of_no_file_has_the_id_of_its_text(self):
        descriptor = celaut_pb2.Descriptor()
        descriptor.formal.add().text = b"class=setting\nname=made-up"
        self.assertEqual(offer._id(descriptor), descriptor_file.formal_id(b"class=setting\nname=made-up"))
        self.assertNotIn(offer._id(descriptor), offer._files())

    def test_an_empty_formal_has_the_empty_id(self):
        self.assertEqual(offer._id(celaut_pb2.Descriptor()), descriptor_file.formal_id(b""))

    def test_tags_and_prose_do_not_change_the_id(self):
        rel = "classes/setting.descriptor"
        descriptor = descriptor_file.load_message(rel)
        other = celaut_pb2.Descriptor()
        other.CopyFrom(descriptor)
        other.tags[:] = ["another"]
        other.prose = "another text"
        self.assertEqual(offer._id(descriptor), offer._id(other))

    def test_the_files_are_the_ids_of_the_formals(self):
        self.assertEqual(offer._files(), {
            descriptor_file.formal_id(descriptor_file.read(f"{descriptor_file.ROOT}/{rel}").formal): rel
            for rel in reversed(descriptor_file.files())})

    def test_an_entry_of_a_limit_has_the_id_of_the_file(self):
        rel = next(r for r in descriptor_file.files() if r.startswith("limits/") and r.endswith(".descriptor"))
        limit = celaut_pb2.Peer().limits.add(value=5)
        limit.descriptor.CopyFrom(descriptor_file.load_message(rel))
        use = offer._Use()
        entry = offer._announcement_entry("limits", limit, use, "code")
        file = descriptor_file.read(f"{descriptor_file.ROOT}/{rel}")
        self.assertEqual(entry["id"], descriptor_file.formal_id(file.formal))
        self.assertEqual(list(use.ids), [entry["id"]])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class UnknownTests(unittest.TestCase):
    def test_an_id_that_no_file_has_is_unknown(self):
        contract = _bitcoin_contract()
        del contract.contract.protocol.formal[:]
        contract.contract.protocol.formal.add().text = b"class=payment-protocol\nname=made-up"
        document = _document([contract])
        expected = descriptor_file.formal_id(b"class=payment-protocol\nname=made-up")
        entry = next(e for e in document["unknown"] if e["id"] == expected)
        self.assertEqual(entry["where"], "announcement.payment_contracts")
        self.assertEqual(entry["reason"], "no file of the contract has this id")
        # It is used, so it is not in `unused` either.
        self.assertNotIn(expected, {e["id"] for e in document["unused"]})

    def test_an_empty_formal_says_so(self):
        contract = _bitcoin_contract()
        contract.contract.ledger.ClearField("formal")
        document = _document([contract])
        empty = descriptor_file.formal_id(b"")
        entry = next(e for e in document["unknown"] if e["id"] == empty)
        self.assertEqual(entry["reason"], "the formal is empty")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RegistryTests(unittest.TestCase):
    def test_each_list_of_the_announcement_names_a_real_field(self):
        peer = celaut_pb2.Peer()
        for name in offer.ANNOUNCED_LISTS:
            self.assertTrue(hasattr(peer, name), name)

    def test_each_writer_is_a_function_of_the_gateway_with_a_place(self):
        for name, writer in gateway.ANNOUNCED_BY.items():
            self.assertIn(name, offer.ANNOUNCED_LISTS)
            self.assertTrue(callable(writer))
            self.assertRegex(offer.code_of(writer), r"^src/gateway/utils\.py:_\w+$")

    def test_a_list_with_no_writer_says_unknown(self):
        registry = {}
        with mock.patch.object(gateway, "ANNOUNCED_BY", registry), \
                mock.patch.object(gateway, "_local_payment_contracts", lambda: [_bitcoin_contract()]):
            document = offer.build()
        self.assertEqual(document["announcement"]["fields"]["payment_contracts"][0]["code"], "unknown")

    def test_a_part_that_cannot_be_read_is_reported_and_does_not_stop_the_rest(self):
        def broken():
            raise RuntimeError("no database")

        with mock.patch.object(gateway, "_local_payment_contracts", broken):
            document = offer.build()
        errors = document["announcement"]["errors"]
        self.assertEqual(len(errors), 1)
        self.assertIn("payment_contracts: no database", errors[0])
        self.assertEqual(document["announcement"]["fields"]["payment_contracts"], [])
        self.assertTrue(document["services"]["settings"])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class BodyFormTests(unittest.TestCase):
    """The ids of descriptors that hold references to the bibliography of a ``Signed.Body``.
    These tests do not use ``policies.py``."""

    @classmethod
    def setUpClass(cls):
        from src.identity import signed
        cls.signed = signed
        peer = celaut_pb2.Peer()
        peer.payment_contracts.add().CopyFrom(_bitcoin_contract())
        arch = peer.resources.add()
        arch.architecture.CopyFrom(descriptor_file.load_message("architectures/linux-amd64.descriptor"))
        cls.peer = peer
        cls.body = signed.body_for(peer, b"\0" * 32)
        cls.bibliography = list(cls.body.bibliography)
        cls.body_peer = celaut_pb2.Peer.FromString(cls.body.content)

    def test_the_refs_of_the_body_are_not_the_refs_of_the_catalog(self):
        # The body changes the index of each reference, so the catalog form gives a wrong id.
        catalog = self.peer.resources[0].architecture
        body = self.body_peer.resources[0].architecture
        self.assertEqual(offer._id(catalog), offer._id(body, self.bibliography))
        self.assertNotEqual(offer._id(catalog), offer._id(body))

    def test_an_entry_with_a_bibliography_has_the_id_of_the_catalog_entry(self):
        use = offer._Use()
        catalog = offer._announcement_entry("resources", self.peer.resources[0], use, "c")
        body = offer._announcement_entry(
            "resources", self.body_peer.resources[0], use, "c", self.bibliography)
        self.assertEqual(catalog["id"], body["id"])
        contract = offer._announcement_entry(
            "payment_contracts", self.peer.payment_contracts[0], use, "c")
        in_body = offer._announcement_entry(
            "payment_contracts", self.body_peer.payment_contracts[0], use, "c", self.bibliography)
        self.assertEqual(contract["id"], in_body["id"])
        self.assertEqual(contract["ledger_id"], in_body["ledger_id"])

    def test_a_signed_announcement_reports_the_same_ids_as_an_unsigned_one(self):
        with mock.patch.object(gateway, "_local_payment_contracts", lambda: [_bitcoin_contract()]):
            signed = offer.build(now=1764579240, sign=True)["announcement"]
            plain = offer.build(now=1764579240, sign=False)["announcement"]
        self.assertTrue(signed["signed"])
        self.assertFalse(plain["signed"])
        for name, entries in plain["fields"].items():
            self.assertEqual([e["id"] for e in entries],
                             [e["id"] for e in signed["fields"][name]], name)
        files = offer._files()
        self.assertTrue(signed["fields"]["payment_contracts"])
        for entries in signed["fields"].values():
            for entry in entries:
                self.assertIn(entry["id"], files)
        self.assertTrue(set(plain["bibliography"]) <= set(signed["bibliography"]))
        self.assertTrue(signed["bibliography"])

    def test_the_bibliography_of_a_signed_announcement_is_the_one_of_the_body(self):
        with mock.patch.object(gateway, "_local_payment_contracts", lambda: [_bitcoin_contract()]):
            report = offer._announcement(offer._Use(), sign=True)
        self.assertTrue(report["signed"])
        files = offer._files()
        self.assertLessEqual(len([i for i in report["bibliography"] if i not in files]), 1)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CommandTests(unittest.TestCase):
    def test_json_is_one_line_with_the_schema(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(gateway, "_local_payment_contracts", lambda: []):
            ok = offer.offer_command(["--json"])
        self.assertTrue(ok)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["schema"], 1)

    def test_text_mode_prints_a_summary(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(gateway, "_local_payment_contracts", lambda: []):
            self.assertTrue(offer.offer_command([]))
        self.assertIn("Announcement", out.getvalue())
        self.assertIn("Not used by the code", out.getvalue())

    def test_an_unknown_argument_is_refused_in_the_shape_asked(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertFalse(offer.offer_command(["--json", "extra"]))
        self.assertIn("error", json.loads(out.getvalue()))

    def test_a_failure_is_an_error_not_a_trace(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(offer, "build", side_effect=RuntimeError("boom")):
            self.assertFalse(offer.offer_command(["--json"]))
        self.assertIn("boom", json.loads(out.getvalue())["error"])


if __name__ == "__main__":
    unittest.main()
