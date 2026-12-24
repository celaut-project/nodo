"""`service.json`'s `api[].protocol_stack` -> the tree `Service.Api.Slot.protocol`.

`api[].protocol` is a list of names of the catalogue, one layer for each name, or an
object with the formal of one protocol. `api[].protocol_stack` declares the layers from
the bottom up, with the same parser as `network[].protocol_stack`. A protocol with no
formal names nothing, so the packer refuses it (#802).

A protocol with a formal must keep its bytes: the spec is hashed into the service id.

`ZipContainerPacker.__init__` runs BuildKit, so it is never called here: `parseApi`
runs on an object built with `__new__` that carries only `json` and `service`.
"""
from tests import network_fixtures
import os
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from protos import celaut_pb2 as celaut
    from src.identity.node_identity import parse_component_formal
    from src.utils import descriptor_file
    from src.identity.transport_stack import layer_paths
    from src.packers.zip_with_dockerfile import ZipContainerPacker
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    ZipContainerPacker = None  # type: ignore[assignment]


def _slots(api):
    packer = ZipContainerPacker.__new__(ZipContainerPacker)
    packer.json = {"api": api}
    packer.service = celaut.Service()
    packer.parseApi()
    return list(packer.service.api.slot)


def _layers(slot):
    """The protocols of the one path of the slot above its transport, from the bottom up."""
    paths = layer_paths(slot.protocol)
    assert len(paths) == 1, paths
    return paths[0][1:]


def _stack(slot):
    """The formal of each layer of ``slot``, as the pairs of its text."""
    return [parse_component_formal(descriptor_file.formal_text(protocol))
            for protocol in _layers(slot)]


@unittest.skipIf(ZipContainerPacker is None, f"packer import failed: {IMPORT_ERROR}")
class TestApiProtocolStack(unittest.TestCase):

    HTTP = {"formal": {"name": "http1.1"}}
    CHAT = {"formal": {"chat.max": "10000"}}

    def test_the_layers_are_kept_in_order(self):
        slot = _slots([{"port": 8080, "transport": "tcp",
                        "protocol_stack": [self.HTTP, self.CHAT]}])[0]
        self.assertEqual(_stack(slot), [{"name": "http1.1"}, {"chat.max": "10000"}])

    def test_an_object_layer_carries_its_formal(self):
        slot = _slots([{"port": 8080, "protocol_stack": [["http2"], self.CHAT]}])[0]
        chat = _layers(slot)[1]
        self.assertEqual(parse_component_formal(descriptor_file.formal_text(chat)), {"chat.max": "10000"})

    def test_each_name_is_one_layer_of_the_catalogue(self):
        for item in ({"protocol": ["http2", "grpc"]},
                     {"protocol_stack": [["http2"], ["grpc"]]},
                     {"protocol_stack": [["http2", "grpc"]]}):
            with self.subTest(item):
                layers = _layers(_slots([{"port": 1, **item}])[0])
                self.assertEqual(
                    [descriptor_file.local_hash(layer) for layer in layers],
                    [descriptor_file.file_hash(f"protocols/address/{name}.descriptor")
                     for name in ("http2", "grpc")])

    def test_each_file_of_the_catalogue_has_a_name(self):
        for rel in descriptor_file.files():
            if rel.startswith("protocols/"):
                name = os.path.basename(rel)[:-len(".descriptor")]
                [layer] = _layers(_slots([{"port": 1, "protocol": [name]}])[0])
                self.assertEqual(descriptor_file.local_hash(layer), descriptor_file.file_hash(rel))

    def test_a_name_that_the_catalogue_does_not_have_is_refused(self):
        for item in ({"protocol": ["grpc", "http"]}, {"protocol_stack": [["grpc"], ["http"]]}):
            with self.assertRaisesRegex(ValueError, "catalogue has no protocol 'http'"):
                _slots([{"port": 1, **item}])

    def test_what_the_node_does_not_know_is_refused_before_the_build(self):
        for item, error in (({"protocol": ["http"]}, "catalogue has no protocol 'http'"),
                            ({"protocol": {"formal": {}}}, "no 'formal'"),
                            ({"transport": "sctp"}, "no transport 'sctp'"),
                            ({"transport": ["tcp", "udp"]}, "more than one transport"),
                            ({"transport": []}, "non-empty string or list")):
            packer = ZipContainerPacker.__new__(ZipContainerPacker)
            packer.json = {"api": [{"port": 1, **item}]}
            with self.subTest(item), self.assertRaisesRegex(ValueError, error):
                packer._validate_service_json_shape()

    def test_an_object_with_no_formal_is_refused(self):
        for formal in ({}, {"formal": None}, {"formal": {}}):
            with self.assertRaisesRegex(ValueError, "no 'formal'"):
                _slots([{"port": 1, "protocol": dict(formal)}])

    def test_an_object_with_tags_or_prose_is_refused(self):
        for extra in ({"tags": ["grpc"]}, {"prose": "p"}):
            with self.subTest(extra), self.assertRaisesRegex(ValueError, "are not sent"):
                _slots([{"port": 1, "protocol": {**self.CHAT, **extra}}])

    def test_an_absent_protocol_gives_only_the_transport(self):
        [slot] = _slots([{"port": 1}])
        self.assertEqual(slot.SerializeToString(),
                         network_fixtures.slot(port=1).SerializeToString())
        self.assertEqual(_layers(slot), [])

    def test_a_service_with_formals_keeps_its_bytes(self):
        """The bytes that the packer wrote before the names of the catalogue: the id of a
        service is the hash of them."""
        [slot] = _slots([{"port": 1, "protocol": self.CHAT}])
        chat = celaut.Descriptor()
        chat.parts.add().text = b"chat.max=10000"
        self.assertEqual(slot.SerializeToString(),
                         network_fixtures.slot(port=1, protocol_stack=[chat]).SerializeToString())

    def test_a_transport_that_the_node_does_not_know_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no transport 'sctp'"):
            _slots([{"port": 1, "transport": "sctp"}])

    def test_one_entry_stack_equals_protocol(self):
        by_stack = _slots([{"port": 1, "protocol_stack": [["grpc"]]}])[0]
        by_protocol = _slots([{"port": 1, "protocol": ["grpc"]}])[0]
        self.assertEqual(by_stack.SerializeToString(), by_protocol.SerializeToString())

    def test_both_keys_are_refused(self):
        with self.assertRaises(ValueError) as caught:
            _slots([{"port": 8080, "protocol": ["grpc"],
                     "protocol_stack": [["http2"], ["grpc"]]}])
        self.assertIn("not both", str(caught.exception))

    def test_an_empty_or_non_list_stack_is_refused(self):
        for stack in ([], "grpc", {"tags": ["http"]}, None, [[]], ["grpc"], [None]):
            with self.assertRaises(ValueError, msg=repr(stack)):
                _slots([{"port": 8080, "protocol_stack": stack}])

    def test_a_bad_layer_is_refused_naming_its_position(self):
        with self.assertRaises(ValueError) as caught:
            _slots([{"port": 8080, "protocol_stack": [
                ["grpc"], {"formal": 4}]}])
        self.assertIn("'protocol_stack'[1]", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
