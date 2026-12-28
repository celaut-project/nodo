"""``claim_publication`` and ``nodo claims publish`` (#849). A real database in memory; the
submission of the proof is replaced."""
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests.reputation_system.test_offchain_reputation import IMPORT_ERROR, _Db, _Signer

if IMPORT_ERROR is None:
    from src.commands import claims as command
    from src.reputation_system import claim_publication
    from src.reputation_system.contracts.ergo import claim_box, opinion_types
    from src.utils import descriptor_file
    from tests.reputation_system.claim_objects import descriptor, key

    SYNONYM, SUBSET = opinion_types.DESCRIPTOR_SYNONYM, opinion_types.DESCRIPTOR_SUBSET


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PublishTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        signer = _Signer()
        signer.__enter__()
        self.addCleanup(signer.__exit__)
        self.submit = mock.patch("src.reputation_system.interface.submit_reputation",
                                 return_value=True).start()
        self.addCleanup(mock.patch.stopall)

    def publish(self, type_name, first="a", second="b", amount=3, positive=True):
        digest = claim_publication.publish(
            type_name, descriptor(first), descriptor(second), amount, positive)
        claim, = self.submit.call_args.kwargs["claims"]
        self.assertEqual((claim.type_name, claim.digest, claim.amount, claim.positive),
                         (type_name, digest, amount, positive))
        return digest, claim.replaces

    def test_the_node_keeps_the_signed_and_reads_its_claim(self):
        digest, replaces = self.publish(SUBSET)
        self.assertEqual(replaces, frozenset())
        self.assertTrue(self.submit.call_args.kwargs["force_submit"])
        self.assertEqual(claim_box.kept_claims({key("a")}),
                         {(bytes.fromhex(digest), SUBSET): (key("a"), key("b"))})

    def test_a_claim_about_the_same_pair_replaces_the_earlier_one(self):
        subset, _ = self.publish(SUBSET)
        synonym, replaces = self.publish(SYNONYM)
        self.assertEqual(replaces, frozenset())
        # The order of a synonym does not matter, and the order of a subset does.
        self.assertEqual(self.publish(SYNONYM, "b", "a", positive=False)[1], {synonym})
        self.assertEqual(self.publish(SUBSET, "b", "a")[1], frozenset())
        self.assertEqual(self.publish(SUBSET, amount=4)[1], {subset})

    def test_a_submission_that_fails_is_an_error_and_keeps_the_signed(self):
        self.submit.return_value = False
        with self.assertRaises(ValueError):
            self.publish(SUBSET)
        self.assertEqual(len(list(self.sql.get_claim_signeds())), 1)

    def test_two_equal_descriptors_are_no_claim(self):
        with self.assertRaises(ValueError):
            self.publish(SUBSET, "a", "a")
        self.submit.assert_not_called()

    def run_command(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            ok = command.claims(["publish", *argv, "--json"])
        return ok, json.loads(out.getvalue())

    def test_the_command_takes_names_of_the_contract_and_files(self):
        path = "contract/descriptors/protocols/address/udp.descriptor"
        ok, found = self.run_command("protocols/address/tcp", path, "--type", "subset",
                                     "--amount", "5", "--against")
        self.assertTrue(ok, found)
        claim, = self.submit.call_args.kwargs["claims"]
        self.assertEqual((claim.digest, claim.amount, claim.positive),
                         (found["published"], 5, False))

    def test_a_relative_path_is_one_of_the_directory_of_the_shell(self):
        with tempfile.TemporaryDirectory() as shell:
            shutil.copy("contract/descriptors/protocols/address/udp.descriptor",
                        os.path.join(shell, "mine.descriptor"))
            with mock.patch.dict(os.environ, {"ORIGINAL_DIR": shell}):
                ok, found = self.run_command("protocols/address/tcp", "mine.descriptor",
                                             "--type", "subset", "--amount", "1")
        self.assertTrue(ok, found)
        tcp, udp = (descriptor_file.file_hash(f"protocols/address/{name}.descriptor")
                    for name in ("tcp", "udp"))
        self.assertEqual(claim_box.kept_claims({tcp}),
                         {(bytes.fromhex(found["published"]), SUBSET): (tcp, udp)})

    def test_the_command_refuses_a_bad_line(self):
        pair = ("protocols/address/tcp", "protocols/address/udp")
        for argv in ((*pair, "--type", "subset"), (*pair, "--amount", "1"),
                     (*pair, "--type", "equal", "--amount", "1"),
                     (*pair, "--type", "subset", "--amount", "0"),
                     (pair[0], "--type", "subset", "--amount", "1"),
                     (pair[0], "no/such/file", "--type", "subset", "--amount", "1")):
            ok, found = self.run_command(*argv)
            self.assertFalse(ok, argv)
        self.submit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
