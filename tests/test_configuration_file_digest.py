"""The writers of the ``ConfigurationFile`` of an instance put each part in digest form before
they join the parts, so they copy no bibliography. The bytes are the ones of the digest form
of the joined message."""
import base64
import json
from pathlib import Path
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.utils import configuration_file, descriptor_file, quantities  # noqa: E402
from src.virtualizers.microvm import launch_spec, rootfs  # noqa: E402
from tests import network_fixtures  # noqa: E402
from tests.bibliography_helper import with_bibliography  # noqa: E402
from tests.own_process import in_own_process  # noqa: E402
from tests.test_bibliography_messages import config_with  # noqa: E402

MB = 1024 * 1024


def _launch_parts():
    """The parts of the file of a guest: each one has a bibliography or a descriptor."""
    stone = descriptor_file.file_id("documents/stone.descriptor").encode()
    config = config_with(b"name=mine\nuses=" + stone)
    config.offer.body = b"signed bytes"
    offer_only = celaut.Configuration()
    offer_only.offer.body = b"signed bytes"
    resolution = with_bibliography(celaut.ConfigurationFile.NetworkResolution(
        network=network_fixtures.network("db"),
        peer_instances=[celaut.Instance(api=celaut.Service.Api(
            slot=[network_fixtures.slot(5000)]))]))
    resolutions = [resolution, celaut.ConfigurationFile.NetworkResolution()]
    return [None, celaut.Configuration(), offer_only, config], resolutions


def _joined(peer, config, resolutions, resources):
    """The message with the parts as they are."""
    from src.gateway.utils import peer_gateway_instance
    cfg = celaut.ConfigurationFile()
    if peer is not None:
        cfg.gateway.CopyFrom(peer_gateway_instance(peer))
    if config:
        cfg.config.CopyFrom(config)
    cfg.network_resolution.extend(resolutions)
    if resources:
        cfg.initial_resources.extend(quantities.resource_quantities(resources))
    return cfg


def _same_bytes(message, joined):
    expected = descriptor_file.digest_form(joined).SerializeToString(deterministic=True)
    assert message.SerializeToString(deterministic=True) == expected


def test_the_file_of_a_guest_has_the_same_bytes():
    peer = celaut.Peer(uri=[celaut.Uri(ip="10.0.0.1", port=1)])
    held = registry_pb2.Sysresources(mem_limit=1024, disk_space=2048)
    configs, resolutions = _launch_parts()
    with patch.object(rootfs, "generate_node_peer_info", return_value=peer), \
            patch.object(configuration_file, "generate_node_peer_info", return_value=peer):
        for config in configs:
            for chosen in (resolutions, []):
                for gateway in (True, False):
                    _same_bytes(
                        rootfs.build_configuration_file(config, held, chosen, gateway),
                        _joined(peer if gateway else None, config, chosen, held))
                _same_bytes(configuration_file.get_config(config, chosen),
                            _joined(peer, config, chosen, None))


def test_the_launch_spec_has_the_same_bytes(tmp_path):
    _, resolutions = _launch_parts()
    launch_spec.write(tmp_path, launch_spec.LaunchSpec(network_resolution=resolutions))
    written = base64.b64decode(json.loads(
        launch_spec.spec_path(tmp_path).read_text())["network_resolution"])
    assert written == descriptor_file.digest_form(
        celaut.ConfigurationFile(network_resolution=resolutions)).SerializeToString()


def _resident(field: str) -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(field):
            return int(line.split()[1]) * 1024
    raise LookupError(field)


@in_own_process
def test_the_file_of_a_guest_copies_no_bibliography():
    size = 64 * MB
    config = celaut.Configuration()
    config.bibliography.add().parts.add(text=b"x" * size)
    config.policies.add().descriptor.parts.add(ref=0)
    Path("/proc/self/clear_refs").write_text("5")  # The peak starts at the memory of now.
    before = _resident("VmRSS")
    rootfs.build_configuration_file(config, None, [], uses_gateway=False)
    # A copy of ``config`` and the reads of its text for the id are two times the size.
    assert _resident("VmHWM") - before < size * 3 / 2
