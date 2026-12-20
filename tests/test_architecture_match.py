"""An architecture is matched by its formal, never by its tags (#714).

``contract/descriptors/architectures/REASON.md``: two architectures are one only if their
formals are equal. The tags are labels for a person.
"""
import unittest
import unittest.mock

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from src.utils import architecture_match, descriptor_file, quantities  # noqa: E402
from src.virtualizers import architecture  # noqa: E402
from tests import architecture_helper as helper  # noqa: E402

FILES = {
    "linux-amd64": "linux/amd64",
    "linux-arm64": "linux/arm64",
    "linux-arm64-any-page": "linux/arm64",
}


def _service(descriptor=None):
    service = celaut.Service()
    if descriptor is not None:
        service.container.architecture.CopyFrom(descriptor)
    return service


def _in_a_bibliography(descriptor):
    """A service that holds ``descriptor`` as one that was packed: its formal points into its
    bibliography, as in a service that came from the wire."""
    service = _service(descriptor)
    descriptor_file.keep_formal_of_repeated(service, {})
    service.bibliography.extend(descriptor_file.message_bibliography([service], {}))
    return service


class CanonicalOfTests(unittest.TestCase):
    def test_each_formal_of_the_contract_is_the_architecture_of_its_node(self):
        for name, canonical in FILES.items():
            with self.subTest(name=name):
                descriptor = descriptor_file.load_message(f"architectures/{name}.descriptor")
                self.assertEqual(architecture_match.canonical_of(descriptor), canonical)

    def test_the_tags_are_not_the_match(self):
        # The formal of arm64 with the tags of amd64 is arm64.
        descriptor = helper.descriptor("linux/arm64")
        del descriptor.tags[:]
        descriptor.tags.extend(["linux/amd64", "amd64", "x86_64"])
        self.assertEqual(architecture_match.canonical_of(descriptor), "linux/arm64")

    def test_tags_with_no_formal_are_no_architecture(self):
        for tags in (["linux/amd64"], ["amd64", "linux/arm64"], []):
            with self.subTest(tags=tags):
                self.assertIsNone(architecture_match.canonical_of(celaut.Descriptor(tags=tags)))
        self.assertIsNone(architecture_match.canonical_of(None))

    def test_a_formal_that_is_not_one_of_the_contract_is_no_architecture(self):
        descriptor = celaut.Descriptor(tags=["linux/amd64"])
        descriptor.formal.add().text = b"another architecture\n"
        self.assertIsNone(architecture_match.canonical_of(descriptor))
        # A change of one byte of a formal of the contract is another architecture.
        changed = helper.descriptor("linux/amd64")
        changed.formal[0].text = bytes(changed.formal[0].text) + b" "
        self.assertIsNone(architecture_match.canonical_of(changed))

    def test_a_formal_in_the_bibliography_of_a_service_is_matched(self):
        for canonical in ("linux/amd64", "linux/arm64"):
            for exact in (True, False):
                with self.subTest(canonical=canonical, exact=exact):
                    service = _in_a_bibliography(helper.descriptor(canonical, exact))
                    self.assertTrue(len(service.bibliography))
                    self.assertEqual(architecture_match.canonical_of_service(service), canonical)

    def test_localize_writes_a_known_formal_in_catalog_form_and_hides_an_unknown_one(self):
        service = _in_a_bibliography(helper.descriptor("linux/arm64"))
        copy = celaut.Descriptor()
        copy.CopyFrom(service.container.architecture)
        quantities.localize_architecture(copy, service.bibliography)
        self.assertEqual(architecture_match.canonical_of(copy), "linux/arm64")
        unknown = celaut.Descriptor(tags=["linux/arm64"])
        unknown.formal.add().text = b"not an architecture\n"
        quantities.localize_architecture(unknown, [])
        self.assertIsNone(architecture_match.canonical_of(unknown))
        empty = celaut.Descriptor(tags=["linux/arm64"])
        quantities.localize_architecture(empty, [])
        self.assertEqual(len(empty.formal), 0)


class MostGeneralTests(unittest.TestCase):
    def test_a_node_announces_the_most_general_architecture_of_its_own(self):
        for canonical, names in architecture_match.ANNOUNCED_FORMALS.items():
            announced = architecture_match.descriptors_of(canonical)
            self.assertEqual(len(announced), len(names))
            self.assertIn(
                descriptor_file.local_hash(architecture_match.most_general_descriptor(canonical)),
                [descriptor_file.local_hash(d) for d in announced])

    def test_the_most_general_of_arm64_does_not_need_a_page_size(self):
        general = architecture_match.most_general_descriptor("linux/arm64")
        self.assertEqual(
            bytes(general.SerializeToString()),
            bytes(descriptor_file.load_message(
                "architectures/linux-arm64-any-page.descriptor").SerializeToString()))
        self.assertNotEqual(
            descriptor_file.local_hash(general),
            descriptor_file.local_hash(
                descriptor_file.load_message("architectures/linux-arm64.descriptor")))

    def test_an_architecture_that_the_contract_does_not_describe_has_none(self):
        with self.assertRaises(KeyError):
            architecture_match.most_general_descriptor("linux/riscv64")
        self.assertEqual(architecture_match.descriptors_of("linux/riscv64"), [])


class GetArchTagTests(unittest.TestCase):
    def test_a_service_is_run_by_the_formal_of_its_architecture(self):
        service = _service(helper.descriptor("linux/amd64"))
        self.assertEqual(architecture.get_arch_tag(service), "linux/amd64")
        self.assertTrue(architecture.check_supported_architecture(service))

    def test_a_service_with_only_tags_is_not_run(self):
        service = _service()
        service.container.architecture.tags.extend(["linux/amd64", "amd64"])
        self.assertIsNone(architecture.get_arch_tag(service))
        self.assertFalse(architecture.check_supported_architecture(service))
        self.assertIsNone(architecture.get_arch_tag(_service()))

    def test_a_service_in_a_bibliography_is_run(self):
        service = _in_a_bibliography(helper.descriptor("linux/amd64"))
        self.assertEqual(architecture.get_arch_tag(service), "linux/amd64")

    def test_an_architecture_that_this_node_does_not_run_is_not_run(self):
        service = _service(helper.descriptor("linux/arm64"))
        with unittest.mock.patch.object(architecture, "_SUPPORTED", {"linux/amd64"}):
            self.assertIsNone(architecture.get_arch_tag(service))

    def test_the_metadata_is_not_a_place_of_the_architecture(self):
        import inspect
        self.assertEqual(list(inspect.signature(architecture.get_arch_tag).parameters), ["service"])
        self.assertFalse(hasattr(architecture, "TRUST_METADATA_ARCHITECTURE"))


class PackerTests(unittest.TestCase):
    """The packer writes the formal of the most general architecture of the binaries."""

    def _packed(self, target):
        from src.packers.zip_with_dockerfile import ZipContainerPacker

        packer = ZipContainerPacker.__new__(ZipContainerPacker)  # __init__ runs BuildKit
        packer.service = celaut.Service()
        packer.target_arch = target
        packer._write_architecture()
        return packer.service

    def test_amd64_is_the_formal_of_amd64(self):
        service = self._packed("linux/amd64")
        self.assertEqual(architecture_match.canonical_of_service(service), "linux/amd64")
        self.assertEqual(
            descriptor_file.local_hash(service.container.architecture),
            descriptor_file.file_hash("architectures/linux-amd64.descriptor"))

    def test_arm64_is_the_formal_that_does_not_need_a_page_size(self):
        service = self._packed("linux/arm64")
        self.assertEqual(
            descriptor_file.local_hash(service.container.architecture),
            descriptor_file.file_hash("architectures/linux-arm64-any-page.descriptor"))
        self.assertNotEqual(
            descriptor_file.local_hash(service.container.architecture),
            descriptor_file.file_hash("architectures/linux-arm64.descriptor"))

    def test_a_node_of_the_architecture_runs_what_the_packer_wrote(self):
        # The packer writes the most general one: each node announces it.
        for canonical in ("linux/amd64", "linux/arm64"):
            written = descriptor_file.local_hash(self._packed(canonical).container.architecture)
            announced = [descriptor_file.local_hash(d)
                         for d in architecture_match.descriptors_of(canonical)]
            self.assertIn(written, announced)


if __name__ == "__main__":
    unittest.main()
