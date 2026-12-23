"""The ConfigurationFile of a launch gives the resources of the start as quantities."""
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.utils import descriptor_file  # noqa: E402
from src.virtualizers.microvm import rootfs  # noqa: E402

MEMORY, DISK = 512 * 1024 ** 2, 3 * 1024 ** 3


def _id(name):
    """The id of the resource file ``name``, as a formal in digest form."""
    fid = descriptor_file.file_id(f"quantities/resources/{name}.descriptor")
    return celaut.Descriptor(parts=[celaut.Descriptor.Part(text=fid.encode())])


class InitialResourcesTest(unittest.TestCase):
    def test_the_file_gives_the_resources_of_the_start(self):
        # The virtualizers give the ``at_init`` end of a local range.
        local = registry_pb2.Resources()
        local.at_init.cpu_period = 100_000
        local.at_init.cpu_quota = 150_000
        local.at_init.mem_limit = MEMORY
        local.at_init.disk_space = DISK

        cfg = rootfs.build_configuration_file(None, local.at_init, [], uses_gateway=False)
        read = celaut.ConfigurationFile()
        read.ParseFromString(cfg.SerializeToString())

        self.assertEqual(read, cfg)
        self.assertEqual(
            [(q.descriptor, q.value) for q in read.initial_resources],
            [(_id("cpu"), 1500), (_id("memory"), MEMORY), (_id("disk"), DISK)])


if __name__ == "__main__":
    unittest.main()
