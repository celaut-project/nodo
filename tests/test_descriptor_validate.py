"""The nested bibliographies: ``descriptor_places``, ``nested_artifacts`` and ``validate`` (#784)."""
import unittest
from unittest.mock import patch

from protos import celaut_pb2 as celaut
from src.packers.service_json import populate_environment_workloads
from src.utils import descriptor_file as df
from src.utils import descriptor_blocks
from src.utils import quantities, service_canonical
from src.utils.cost_functions.workload_admission import group_request
from src.utils.formal_parts import FormalPartsError

MEMORY = "quantities/resources/memory.descriptor"
READ_MODE = "policies/filesystem_root/read_mode.descriptor"


def _descriptor(*parts):
    """A descriptor with ``parts``: bytes for a text, an int for a reference."""
    out = celaut.Descriptor()
    for part in parts:
        if isinstance(part, bytes):
            out.parts.add().text = part
        else:
            out.parts.add().ref = part
    return out


def _guard(place, *entries):
    """A message with one place and a bibliography."""
    return celaut.RecursionGuard(policies=[celaut.Policy(descriptor=place)], bibliography=entries)


def _child_of(service):
    """The service of a new workload of ``service``."""
    workload = service.initial_environment_workload.add().any_of.add().workloads.add(count=1)
    workload.dependency.service.SetInParent()
    return workload.dependency.service


def _set_policy(service, place):
    service.container.init.policies.add().descriptor.CopyFrom(place)


class ValidateTests(unittest.TestCase):

    def test_a_valid_message_passes(self):
        df.validate(celaut.RecursionGuard())
        df.validate(_guard(_descriptor(b"a", 1), _descriptor(b"b"), _descriptor(b"c", 0)))

    def test_the_bibliography_that_this_node_writes_passes(self):
        guard = celaut.RecursionGuard(policies=[celaut.Policy(descriptor=df.load_message(READ_MODE))])
        guard.bibliography.extend(df.message_bibliography([guard]))
        df.validate(guard)

    def test_a_reference_out_of_range_is_refused(self):
        with self.assertRaises(FormalPartsError):
            df.validate(_guard(_descriptor(b"a", 1), _descriptor(b"b")))
        with self.assertRaises(FormalPartsError):
            df.validate(_guard(_descriptor(b"a"), _descriptor(b"b", 7)))
        with self.assertRaises(FormalPartsError):
            df.validate(_guard(_descriptor(b"a", 0)))

    def test_a_cycle_is_refused(self):
        with self.assertRaisesRegex(FormalPartsError, "cycle"):
            df.validate(_guard(_descriptor(b"a", 0), _descriptor(b"b", 1), _descriptor(b"c", 0)))
        with self.assertRaisesRegex(FormalPartsError, "cycle"):
            df.validate(_guard(_descriptor(b"a"), _descriptor(b"b", 0)))

    def test_a_formal_that_is_not_in_normal_form_is_refused(self):
        for bad in (_descriptor(b""), _descriptor(b"a", b"b"),
                    celaut.Descriptor(parts=[celaut.Descriptor.Part()])):
            with self.subTest(bad=str(bad)):
                with self.assertRaises(FormalPartsError):
                    df.validate(_guard(bad))
                with self.assertRaises(FormalPartsError):
                    df.validate(_guard(_descriptor(b"a"), bad))

    def test_a_message_with_no_bibliography_cannot_have_a_reference(self):
        df.validate(celaut.Policy(descriptor=_descriptor(b"a")))
        with self.assertRaises(FormalPartsError):
            df.validate(celaut.Policy(descriptor=_descriptor(b"a", 0)))

    def test_a_nested_message_is_read_with_its_own_bibliography(self):
        inner = _guard(_descriptor(b"a", 1), _descriptor(b"b"), _descriptor(b"c"))
        config = celaut.Configuration(policies=inner.policies, bibliography=inner.bibliography)
        file = celaut.ConfigurationFile(config=config)
        # The reference 1 is in the range of the inner list only.
        df.validate(file)
        file.bibliography.add().CopyFrom(_descriptor(b"x"))
        df.validate(file)
        # The outer list does not repair the inner one.
        del file.config.bibliography[1:]
        file.bibliography.add().CopyFrom(_descriptor(b"y"))
        with self.assertRaises(FormalPartsError):
            df.validate(file)

    def test_a_fault_at_any_depth_is_found(self):
        faults = {
            "range": (_descriptor(b"a", 3), []),
            "cycle": (_descriptor(b"a"), [_descriptor(b"b", 0)]),
            "normal form": (_descriptor(b"a", b"b"), []),
        }
        for name, (place, entries) in faults.items():
            with self.subTest(name):
                service = celaut.Service()
                grandchild = _child_of(_child_of(service))
                df.validate(service)
                _set_policy(grandchild, place)
                grandchild.bibliography.extend(entries)
                with self.assertRaises(FormalPartsError):
                    df.validate(service)
                with self.assertRaises(service_canonical.ServiceNotCanonical):
                    service_canonical.enforce_bibliography(service)


class NestedPlacesTests(unittest.TestCase):

    def test_the_places_of_a_nested_message_with_a_bibliography_are_not_in_the_result(self):
        service = celaut.Service()
        _set_policy(service, _descriptor(b"outer"))
        child = _child_of(service)
        _set_policy(child, _descriptor(b"child"))
        _set_policy(_child_of(child), _descriptor(b"grandchild"))

        def texts(message):
            return [d.parts[0].text for d in df.descriptor_places(message)]

        self.assertEqual(texts(service), [b"outer"])
        # The argument is not nested, and it has a bibliography too.
        self.assertEqual(texts(child), [b"child"])
        self.assertEqual([texts(m) for m in df.nested_artifacts(service)], [[b"child"], [b"grandchild"]])

    def test_the_bibliography_of_the_outer_message_does_not_change_the_nested_one(self):
        config = celaut.Configuration(policies=[celaut.Policy(descriptor=df.load_message(READ_MODE))])
        config.bibliography.extend(df.message_bibliography([config]))
        before = config.SerializeToString()
        file = celaut.ConfigurationFile(config=config)
        file.initial_resources.add(value=1).descriptor.CopyFrom(df.load_message(MEMORY))
        file.bibliography.extend(df.message_bibliography([file]))
        self.assertEqual(file.config.SerializeToString(), before)
        df.validate(file)
        self.assertTrue(df.equal(file.config.policies[0].descriptor, file.config.bibliography,
                                 df.load_message(READ_MODE), None))


class ServiceOfAWorkloadTests(unittest.TestCase):
    """The packer gives the service of a workload its own bibliography, and the readers use it."""

    def _service(self, **dependency):
        service = celaut.Service()
        # These tests read the texts of the dependency: with no block, they are inline.
        with patch.object(descriptor_blocks, "MIN_BLOCK_TEXT", 1 << 40):
            populate_environment_workloads(service.initial_environment_workload, [
                {"any_of": [{"workloads": [{"count": 1, "dependency": {
                    "service": {"container": {"resources": {"at_init": {"mem_limit": 400}}}},
                    **dependency,
                }}]}]}], descriptor_blocks.NestedBlocks())
        # The outer service has another bibliography, as the packer writes it.
        _set_policy(service, df.load_message(READ_MODE))
        service.bibliography.extend(df.message_bibliography([service]))
        return service

    def test_the_node_accepts_it_and_reads_its_resources(self):
        service = self._service()
        service_canonical.enforce_bibliography(service)
        workload = service.initial_environment_workload[0].any_of[0].workloads[0]
        self.assertTrue(workload.dependency.service.bibliography)
        request = group_request(workload)
        self.assertEqual(quantities.announcement_of(request).mem_limit, 400)

    def test_the_hash_of_a_complete_service_covers_its_final_bytes(self):
        from src.utils.verify import get_service_list_of_hashes

        dependency = self._service(is_completed=True) \
            .initial_environment_workload[0].any_of[0].workloads[0].dependency
        hashes = get_service_list_of_hashes(dependency.service.SerializeToString())
        self.assertEqual({h.value for h in dependency.hash}, {h.value for h in hashes})

    def test_the_reports_read_it(self):
        from src.commands import service_message
        from src.utils import service_report

        service = self._service()
        workload = service.initial_environment_workload[0].any_of[0].workloads[0]
        self.assertIn("reserving", service_report._workload_text(workload))
        places = {p["path"]: p for p in service_message._places(service)}
        path = ("initial_environment_workload[0].any_of[0].workloads[0]"
                ".dependency.service.container.resources.at_init[0].descriptor")
        self.assertEqual(places[path]["id"], df.file_id(MEMORY))
        report = service_message._bibliography(service, list(places.values()), {})
        self.assertIsNone(report["problem"])


if __name__ == "__main__":
    unittest.main()
