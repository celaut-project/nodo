"""``AttrHashTag.key`` is the field number of a part in the message that contains it.

The packer wrote 1 for the container, and then 2, but ``Service.container`` is field 3
in the contract now. This pins the packer to the field numbers of the schema. (The node no
longer reads the architecture from the metadata: it reads its formal, #714.)
"""
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.virtualizers import architecture
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


class PackerContainerKeyTests(unittest.TestCase):
    def test_the_packer_writes_the_container_by_its_field_number(self):
        # The packer imports heavy build tooling, so its source is read as text.
        import os
        path = os.path.join(os.path.dirname(__file__), "..", "src", "packers", "zip_with_dockerfile.py")
        source = open(path, encoding="utf-8").read()
        self.assertIn('key=celaut.Service.DESCRIPTOR.fields_by_name["container"].number', source)
        self.assertIn(
            'key=celaut.Service.Container.DESCRIPTOR.fields_by_name["filesystem"].number', source)
        self.assertNotIn("key=1,  # Container attr.", source)
        self.assertNotIn("key=2,  # Service.container", source)


if __name__ == "__main__":
    unittest.main()
