"""The ConfigurationFile of a launch gives the resources of the start as quantities."""
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.utils import descriptor_file  # noqa: E402
from src.virtualizers.microvm import rootfs  # noqa: E402

MEMORY, DISK = 512 * 1024 ** 2, 3 * 1024 ** 3


def _formal(name):
    """The local hash of the resource file ``name``, read from the contract."""
    return descriptor_file.local_hash(
        descriptor_file.load_message(f"quantities/resources/{name}.descriptor"))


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
            [(descriptor_file.local_hash(q.descriptor), q.value) for q in read.initial_resources],
            [(_formal("cpu"), 1500), (_formal("memory"), MEMORY), (_formal("disk"), DISK)])


if __name__ == "__main__":
    unittest.main()
