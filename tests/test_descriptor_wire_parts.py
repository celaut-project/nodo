"""A descriptor on the wire is a list of parts and nothing else (#802).

The tags and the prose of a descriptor file are not sent. A descriptor with no part is not
valid.
"""
import hashlib
import os
import tempfile
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from cryptography.hazmat.primitives.asymmetric import ed25519

from protos import celaut_pb2 as celaut
from src.identity import schemas, signed
from src.payment_system.payment_process import payment_bibliography_error, payment_message
from src.utils import descriptor_file as df
from src.utils import descriptor_blocks
from src.utils.formal_parts import FormalPartsError

MEMORY = "quantities/resources/memory.descriptor"


def _write(root: str, rel: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
    with open(os.path.join(root, rel), "wb") as handle:
        handle.write(data)


class TheWireTests(unittest.TestCase):

    def test_a_descriptor_has_the_field_parts_only(self):
        self.assertEqual([f.name for f in celaut.Descriptor.DESCRIPTOR.fields], ["parts"])

    def test_an_entry_of_a_bibliography_has_no_other_field(self):
        service = celaut.Service()
        service.container.architecture.CopyFrom(
            df.load_message("architectures/linux-amd64.descriptor"))
        entries = df.message_bibliography([service])
        self.assertTrue(entries)
        for entry in entries:
            self.assertEqual([field.name for field, _ in entry.ListFields()], ["parts"])

    def test_the_tags_and_the_prose_of_a_file_do_not_change_the_message(self):
        hashes = []
        for head in (b"tags: one\n\nSome prose.\n", b"tags: two, three\n\nOther prose.\n"):
            with tempfile.TemporaryDirectory() as root:
                _write(root, "things/thing.descriptor", head + b"\n=== formal\nname=thing\n")
                service = celaut.Service()
                service.container.architecture.CopyFrom(
                    df.load_message("things/thing.descriptor", root=root))
                hashes.append(hashlib.sha3_256(
                    service.SerializeToString(deterministic=True)).hexdigest())
        self.assertEqual(hashes[0], hashes[1])


class NoPartTests(unittest.TestCase):
    """A descriptor with no part is refused."""

    def test_in_a_service(self):
        service = celaut.Service()
        service.container.architecture.SetInParent()
        with self.assertRaisesRegex(FormalPartsError, "no part"):
            df.validate(service)

    def test_in_a_signed(self):
        key = ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        peer = celaut.Peer(ts=7)
        peer.limits.add(value=10).descriptor.CopyFrom(df.load_message(MEMORY))
        good = signed.wrap_with(peer, key)
        self.assertIsNotNone(signed.open_signed(good, celaut.Peer))
        body = celaut.Signed.Body.FromString(good.body)
        content = celaut.Peer.FromString(body.content)
        content.limits[0].descriptor.ClearField("parts")
        body.content = content.SerializeToString()
        data = body.SerializeToString()
        self.assertIsNone(signed.open_signed(
            celaut.Signed(body=data, signature=key.sign(data)), celaut.Peer))

    def test_in_a_payment(self):
        contract = celaut.Contract(
            ledger=df.load_message("ledgers/ergo-mainnet.descriptor"),
            protocol=df.load_message("contracts/payment/" + next(
                name for name in sorted(os.listdir(os.path.join(df.ROOT, "contracts", "payment")))
                if name.endswith(".descriptor"))))
        payment = descriptor_blocks.inline(payment_message("token", 1, contract))
        self.assertIsNone(payment_bibliography_error(payment))
        payment.contract.protocol.ClearField("parts")
        self.assertIn("no part", payment_bibliography_error(payment))


if __name__ == "__main__":
    unittest.main()
