"""``src/utils/keyvalue.py``: the one place the ``repeated *KeyValue`` fields are read
and written, and the ``service.json`` object syntax that survives the change.

The wire format and the service id are tested in ``tests/test_keyvalue_wire.py``.
"""
import json
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from google.protobuf import json_format  # noqa: E402

from protos import celaut_pb2 as celaut, pack_pb2  # noqa: E402
from protos import registry_pb2
from src.packers.service_json import (  # noqa: E402
    parse_service_spec,
    populate_environment_workloads,
)
from src.utils import descriptor_file, keyvalue, quantities, rates  # noqa: E402
from src.utils import descriptor_blocks  # noqa: E402
from src.utils.benchmark import parse_benchmark  # noqa: E402

PACKER_IMPORT_ERROR = None
try:
    from src.packers.zip_with_dockerfile import ZipContainerPacker
except Exception as import_exc:  # pragma: no cover - environment-dependent
    PACKER_IMPORT_ERROR = import_exc


def _value(text: str):
    """A ``Descriptor`` that holds ``text``."""
    return celaut.Descriptor(parts=[celaut.Descriptor.Part(text=text.encode())])


def _wire(*entries):
    """A Contract holding these (key, value) xattr entries, in this order."""
    contract = celaut.Contract()
    for key, value in entries:
        entry = contract.xattrs.add()
        entry.key = key
        entry.value = value
    return contract


class ReadTests(unittest.TestCase):

    def test_to_dict_is_last_wins_like_a_map(self):
        contract = _wire(("k", b"first"), ("other", b"x"), ("k", b"last"))
        self.assertEqual(keyvalue.to_dict(contract.xattrs), {"k": b"last", "other": b"x"})

    def test_get_contains_and_default(self):
        contract = _wire(("k", b"first"), ("k", b"last"), ("empty", b""))
        self.assertEqual(keyvalue.get(contract.xattrs, "k"), b"last")
        self.assertEqual(keyvalue.get(contract.xattrs, "empty", b"default"), b"")
        self.assertEqual(keyvalue.get(contract.xattrs, "absent", b"default"), b"default")
        self.assertIsNone(keyvalue.get(contract.xattrs, "absent"))
        self.assertTrue(keyvalue.contains(contract.xattrs, "empty"))
        self.assertFalse(keyvalue.contains(contract.xattrs, "absent"))

    def test_reading_a_key_does_not_create_it(self):
        # The way `map[key]` did.
        contract = celaut.Contract()
        keyvalue.get(contract.xattrs, "k")
        keyvalue.contains(contract.xattrs, "k")
        self.assertEqual(len(contract.xattrs), 0)

    def test_items_and_keys_are_sorted_and_resolved(self):
        contract = _wire(("b", b"1"), ("a", b"2"), ("b", b"3"))
        self.assertEqual(keyvalue.items(contract.xattrs), [("a", b"2"), ("b", b"3")])
        self.assertEqual(keyvalue.keys(contract.xattrs), ("a", "b"))

    def test_message_values_are_returned_whole(self):
        container = celaut.Service.Container()
        keyvalue.from_dict(container.environment_variables, {"EXEC": _value("5")})
        self.assertEqual(
            keyvalue.get(container.environment_variables, "EXEC"), _value("5")
        )

    def test_duplicate_keys(self):
        contract = _wire(("b", b"1"), ("a", b"2"), ("b", b"3"), ("a", b"4"), ("c", b"5"))
        self.assertEqual(keyvalue.duplicate_keys(contract.xattrs), ["a", "b"])
        with self.assertRaisesRegex(keyvalue.DuplicateKeyError, "xattrs repeats key.*a, b"):
            keyvalue.check_unique(contract.xattrs, "xattrs")
        keyvalue.check_unique(_wire(("a", b"1"), ("b", b"2")).xattrs)

    def test_is_canonical(self):
        self.assertTrue(keyvalue.is_canonical(_wire(("a", b""), ("b", b"")).xattrs))
        self.assertTrue(keyvalue.is_canonical(_wire().xattrs))
        self.assertFalse(keyvalue.is_canonical(_wire(("b", b""), ("a", b"")).xattrs))
        self.assertFalse(keyvalue.is_canonical(_wire(("a", b""), ("a", b"")).xattrs))
        self.assertFalse(keyvalue.is_canonical(_wire(("", b"")).xattrs))


class WriteTests(unittest.TestCase):

    def test_from_dict_writes_sorted_whatever_the_input_order(self):
        for order in (["b", "a", "c"], ["c", "b", "a"], ["a", "b", "c"]):
            contract = celaut.Contract()
            keyvalue.from_dict(contract.xattrs, {key: key.encode() for key in order})
            self.assertEqual([e.key for e in contract.xattrs], ["a", "b", "c"])

    def test_from_dict_replaces_what_was_there(self):
        contract = _wire(("old", b"1"))
        keyvalue.from_dict(contract.xattrs, {"new": b"2"})
        self.assertEqual(keyvalue.to_dict(contract.xattrs), {"new": b"2"})
        keyvalue.from_dict(contract.xattrs, {})
        self.assertEqual(len(contract.xattrs), 0)

    def test_set_value_updates_in_place_and_keeps_the_list_sorted(self):
        contract = celaut.Contract()
        keyvalue.set_value(contract.xattrs, "m", b"1")
        keyvalue.set_value(contract.xattrs, "a", b"2")
        keyvalue.set_value(contract.xattrs, "z", b"3")
        keyvalue.set_value(contract.xattrs, "m", b"4")
        self.assertEqual([(e.key, e.value) for e in contract.xattrs],
                         [("a", b"2"), ("m", b"4"), ("z", b"3")])

    def test_update_is_dict_update(self):
        contract = _wire(("a", b"1"), ("b", b"2"))
        keyvalue.update(contract.xattrs, {"b": b"3", "c": b"4"})
        self.assertEqual(keyvalue.to_dict(contract.xattrs), {"a": b"1", "b": b"3", "c": b"4"})
        self.assertTrue(keyvalue.is_canonical(contract.xattrs))

    def test_update_collapses_a_repeated_key_to_what_it_read_as(self):
        contract = _wire(("k", b"first"), ("k", b"last"))
        keyvalue.update(contract.xattrs, {"other": b"x"})
        self.assertEqual([(e.key, e.value) for e in contract.xattrs],
                         [("k", b"last"), ("other", b"x")])

    def test_delete_removes_every_entry_for_the_key(self):
        contract = _wire(("a", b"1"), ("k", b"first"), ("k", b"last"))
        self.assertTrue(keyvalue.delete(contract.xattrs, "k"))
        self.assertEqual(keyvalue.to_dict(contract.xattrs), {"a": b"1"})
        self.assertFalse(keyvalue.delete(contract.xattrs, "k"))
        self.assertEqual(keyvalue.to_dict(contract.xattrs), {"a": b"1"})

    def test_an_empty_value_and_a_zero_are_kept(self):
        contract = celaut.Contract()
        keyvalue.set_value(contract.xattrs, "k", b"")
        self.assertTrue(keyvalue.contains(contract.xattrs, "k"))
        self.assertTrue(contract.xattrs[0].HasField("value"))

        sysres = registry_pb2.Sysresources()
        keyvalue.set_value(sysres.benchmark, "a", 0)
        self.assertEqual(keyvalue.get(sysres.benchmark, "a"), 0)
        self.assertTrue(sysres.benchmark[0].HasField("value"))

    def test_a_key_must_be_a_non_empty_string(self):
        contract = celaut.Contract()
        for bad in ("", b"bytes", None, 3):
            with self.subTest(key=bad):
                with self.assertRaises(ValueError):
                    keyvalue.from_dict(contract.xattrs, {bad: b"v"})
                with self.assertRaises(ValueError):
                    keyvalue.set_value(contract.xattrs, bad, b"v")
        self.assertEqual(len(contract.xattrs), 0)

    def test_a_refused_write_leaves_the_list_as_it_was(self):
        contract = _wire(("a", b"1"))
        with self.assertRaises(ValueError):
            keyvalue.from_dict(contract.xattrs, {"b": b"2", "": b"3"})
        with self.assertRaises(ValueError):
            keyvalue.update(contract.xattrs, {"b": b"2", "": b"3"})
        self.assertEqual(keyvalue.to_dict(contract.xattrs), {"a": b"1"})

    def test_message_values_survive_update_and_delete(self):
        # A list with message values: DescriptorKeyValue (Peer.rates and
        # Slot.mu_per_call, the AmountKeyValue lists, are not in the contract now).
        env = celaut.Service.Container().environment_variables
        keyvalue.from_dict(env, {
            "a": _value("1"), "b": _value("2"),
        })
        keyvalue.set_value(env, "c", _value("3"))
        keyvalue.delete(env, "a")
        self.assertEqual(
            {k: v.parts[0].text.decode() for k, v in keyvalue.items(env)}, {"b": "2", "c": "3"}
        )
        # The value is copied in: changing the source afterwards changes nothing.
        source = _value("9")
        keyvalue.set_value(env, "d", source)
        source.parts[0].text = b"10"
        self.assertEqual(keyvalue.get(env, "d").parts[0].text, b"9")

    def test_from_dict_of_a_field_read_from_another_message(self):
        # The copy idiom: a list filled from the same list of another message.
        source = celaut.Service.Container()
        keyvalue.from_dict(source.environment_variables, {"X": _value("1")})
        target = pack_pb2.Service.Container()
        keyvalue.from_dict(
            target.environment_variables, keyvalue.to_dict(source.environment_variables)
        )
        self.assertEqual(target.environment_variables[0].value.parts[0].text, b"1")


class ServiceJsonObjectSyntaxTests(unittest.TestCase):
    """service.json keeps ``{"KEY": value}``; the entry list is built when it is read."""

    def test_the_order_an_author_types_keys_in_does_not_reach_the_bytes(self):
        def parsed(mapping):
            return parse_service_spec(
                {"container": {"resources": {"at_init": {"benchmark": mapping}}}}, descriptor_blocks.NestedBlocks()
            )

        forward = parsed({"flt_ops_per_sec": 1, "int_ops_per_sec": 2, "sha256_hashes_per_sec": 3})
        backward = parsed({"sha256_hashes_per_sec": 3, "int_ops_per_sec": 2, "flt_ops_per_sec": 1})
        self.assertEqual(forward.SerializeToString(), backward.SerializeToString())
        self.assertEqual(len(forward.container.resources.benchmarks), 3)

    def test_camel_case_field_names_are_found_too(self):
        service = parse_service_spec({"container": {"environmentVariables": {"A": {"parts": [{"text": "cA=="}]}}}}, descriptor_blocks.NestedBlocks())
        self.assertEqual(keyvalue.get(service.container.environment_variables, "A").parts[0].text, b"p")

    def test_the_protobuf_list_shape_is_accepted_and_sorted(self):
        # A score is a Quantity with the formal of its benchmark, so the keys are
        # names of benchmarks; the scores are in container.resources.benchmarks.
        service = parse_service_spec({"container": {"resources": {"at_init": {"benchmark": [
            {"key": "sha256_hashes_per_sec", "value": "2"}, {"key": "int_ops_per_sec", "value": "1"},
        ]}}}}, descriptor_blocks.NestedBlocks())
        self.assertEqual(
            [e.key for e in quantities.at_init_of(service.container.resources).benchmark],
            ["int_ops_per_sec", "sha256_hashes_per_sec"],
        )
        self.assertEqual(
            [descriptor_file.local_hash(q.descriptor) for q in service.container.resources.benchmarks],
            [quantities.BENCHMARK_FORMALS["int_ops_per_sec"],
             quantities.BENCHMARK_FORMALS["sha256_hashes_per_sec"]],
        )

    def test_an_empty_value_written_explicitly_is_kept(self):
        service = parse_service_spec(
            {"container": {"resources": {"at_init": {"benchmark": {"int_ops_per_sec": 0}}}}}, descriptor_blocks.NestedBlocks())
        score = service.container.resources.benchmarks[0]
        self.assertTrue(score.HasField("value"))
        self.assertEqual(score.value, 0)
        again = celaut.Service()
        again.ParseFromString(service.SerializeToString())
        self.assertTrue(again.container.resources.benchmarks[0].HasField("value"))
        self.assertEqual(again.SerializeToString(), service.SerializeToString())

    def test_a_list_that_repeats_a_key_is_refused(self):
        with self.assertRaisesRegex(ValueError, "repeats key.*a"):
            parse_service_spec({"container": {"resources": {"at_init": {"benchmark": [
                {"key": "a", "value": "1"}, {"key": "a", "value": "2"},
            ]}}}}, descriptor_blocks.NestedBlocks())

    def test_an_object_that_repeated_a_key_in_the_file_is_refused(self):
        text = ('{"container": {"resources": {"at_init": {"benchmark": '
                '{"int_ops_per_sec": 1, "flt_ops_per_sec": 2, "int_ops_per_sec": 3}}}}}')
        document = json.loads(text, object_pairs_hook=keyvalue.json_object_hook)
        with self.assertRaisesRegex(
                ValueError, r"container\.resources\.at_init\.benchmark repeats key.*int_ops_per_sec"):
            parse_service_spec(document, descriptor_blocks.NestedBlocks())
        # Read without the hook, the loader cannot know -- which is why the packer uses it.
        parse_service_spec(json.loads(text), descriptor_blocks.NestedBlocks())

    def test_a_value_the_protobuf_parser_rejects_is_still_an_error(self):
        with self.assertRaises(ValueError):
            parse_service_spec({"container": {"resources": {"at_most": {
                "benchmark": {"int_ops_per_sec": "not a number"},
            }}}}, descriptor_blocks.NestedBlocks())

    @staticmethod
    def _workload(at_init):
        return [{"any_of": [{"workloads": [{"count": 1, "dependency": {
            "service": {"container": {"resources": {"at_init": at_init}}},
        }}]}]}]

    def test_a_workload_group_resources_object(self):
        service = pack_pb2.Service()
        # This test reads the texts of the dependency: with no block, they are inline.
        with patch.object(descriptor_blocks, "MIN_BLOCK_TEXT", 1 << 40):
            populate_environment_workloads(service.possible_environment_workload, self._workload({
                "benchmark": {"sha256_hashes_per_sec": 1, "int_ops_per_sec": 2},
            }), descriptor_blocks.NestedBlocks())
        workload = service.possible_environment_workload[0].any_of[0].workloads[0]
        nested = workload.dependency.service
        self.assertEqual(
            [e.key for e in quantities.at_init_of(nested.container.resources, nested.bibliography).benchmark],
            ["int_ops_per_sec", "sha256_hashes_per_sec"],
        )

    def test_a_workload_group_that_repeats_a_key_is_refused(self):
        resources = json.loads(
            '{"benchmark": {"a": 1, "a": 2}}', object_pairs_hook=keyvalue.json_object_hook
        )
        with self.assertRaisesRegex(ValueError, "repeats key.*a"):
            populate_environment_workloads(
                pack_pb2.Service().possible_environment_workload, self._workload(resources),
                descriptor_blocks.NestedBlocks()
            )

    def test_benchmark_refuses_a_repeated_key(self):
        value = json.loads('{"a": 1, "a": 2}', object_pairs_hook=keyvalue.json_object_hook)
        with self.assertRaisesRegex(ValueError, "resources.at_most.benchmark repeats key"):
            parse_benchmark(value, "resources.at_most.benchmark")
        self.assertEqual(parse_benchmark({"a": 1, "b": 2}, "p"), {"a": 1, "b": 2})

    def test_json_objects_to_entries_does_not_modify_its_input(self):
        document = {"container": {"resources": {"at_init": {"benchmark": {"b": 2, "a": 1}}}}}
        keyvalue.json_objects_to_entries(document, celaut.Service.DESCRIPTOR)
        self.assertEqual(list(document["container"]["resources"]["at_init"]["benchmark"]), ["b", "a"])


@unittest.skipIf(
    PACKER_IMPORT_ERROR is not None, f"Missing runtime dependencies: {PACKER_IMPORT_ERROR}"
)
class PackerTests(unittest.TestCase):

    @staticmethod
    def _packer(service_json_text):
        packer = ZipContainerPacker.__new__(ZipContainerPacker)
        packer.json = json.loads(service_json_text, object_pairs_hook=keyvalue.json_object_hook)
        packer.service = pack_pb2.Service()
        return packer

    def test_mu_per_call_is_packed_sorted_from_the_object(self):
        one = self._packer('{"api": [{"port": 8, "protocol": ["grpc"], '
                           '"mu_per_call": {"b": 2, "a": 1, "c": 3}}]}')
        two = self._packer('{"api": [{"port": 8, "protocol": ["grpc"], '
                           '"mu_per_call": {"c": 3, "a": 1, "b": 2}}]}')
        one.parseApi()
        two.parseApi()
        # Each price is a Rate of the formal `call`, its scope the name of the method.
        slot = one.service.api.slot[0]
        self.assertEqual([(bytes(r.scope), r.value.n) for r in slot.rates],
                         [(b"a", "1"), (b"b", "2"), (b"c", "3")])
        self.assertEqual({k: v.n for k, v in rates.call_rates(slot).items()},
                         {"a": "1", "b": "2", "c": "3"})
        self.assertEqual(one.service.SerializeToString(), two.service.SerializeToString())

    def test_mu_per_call_refuses_a_repeated_key(self):
        packer = self._packer('{"api": [{"port": 8, "protocol": ["grpc"], '
                              '"mu_per_call": {"a": 1, "a": 2}}]}')
        with self.assertRaisesRegex(ValueError, r"api\[8\]\.mu_per_call repeats key.*a"):
            packer.parseApi()

    def test_benchmark_is_packed_sorted_and_refuses_a_repeated_key(self):
        # The scores are written into the local message (registry Sysresources), then
        # into container.resources.benchmarks as Quantity.
        packer = self._packer(
            '{"resources": {"at_init": {"benchmark": {"b_op": 2, "a_op": 1}}}}'
        )
        at_init = registry_pb2.Sysresources()
        keyvalue.from_dict(at_init.benchmark, packer._benchmarks())
        self.assertEqual([e.key for e in at_init.benchmark], ["a_op", "b_op"])
        with self.assertRaisesRegex(ValueError, "benchmark repeats key"):
            self._packer(
                '{"resources": {"at_init": {"benchmark": {"a": 1, "a": 2}}}}'
            )._benchmarks()


class PublishedJsonTests(unittest.TestCase):
    """The Peer JSON published on-chain keeps the object shape a map produced."""

    def _peer(self):
        # Peer.rates is a list of Rate now, not a key/value list: the key/value field
        # of a Peer is the xattrs of each payment contract.
        peer = celaut.Peer()
        contract = peer.payment_contracts.add().contract
        contract.ledger.parts.add().text = b"ergo"
        keyvalue.from_dict(contract.xattrs, {"token_id": b"\xaa", "script": b"\x01\x02"})
        return peer

    def test_key_value_fields_are_objects(self):
        published = json.loads(keyvalue.message_to_json(self._peer()))
        self.assertEqual(
            published["paymentContracts"][0]["contract"]["xattrs"],
            {"script": "AQI=", "token_id": "qg=="},
        )

    def test_it_matches_what_protobuf_wrote_for_the_map(self):
        # Same document as MessageToJson of the map-based Peer, key for key.
        from tests import legacy_map_schema

        pool, _ = legacy_map_schema.build()
        old = legacy_map_schema.message_class(pool, "legacy_celaut.Peer")()
        contract = old.payment_contracts.add().contract
        contract.ledger.parts.add().text = b"ergo"
        contract.xattrs["token_id"] = b"\xaa"
        contract.xattrs["script"] = b"\x01\x02"
        self.assertEqual(
            json.loads(keyvalue.message_to_json(self._peer())),
            json.loads(json_format.MessageToJson(old)),
        )

    def test_it_reads_back_through_the_object_syntax(self):
        peer = self._peer()
        document = keyvalue.message_to_dict(peer)
        again = celaut.Peer()
        json_format.ParseDict(
            keyvalue.json_objects_to_entries(document, celaut.Peer.DESCRIPTOR), again
        )
        self.assertEqual(again.SerializeToString(), peer.SerializeToString())

    def test_the_plain_protobuf_shape_is_a_list_and_reads_back_too(self):
        peer = self._peer()
        again = celaut.Peer()
        json_format.ParseDict(json_format.MessageToDict(peer), again)
        self.assertEqual(again.SerializeToString(), peer.SerializeToString())
        self.assertIsInstance(
            json_format.MessageToDict(peer)["paymentContracts"][0]["contract"]["xattrs"], list
        )


if __name__ == "__main__":
    unittest.main()
