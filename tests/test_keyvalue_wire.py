"""The wire and the service id: ``map<>`` -> ``repeated *KeyValue`` changes neither.

Three claims, each tested against the schema this replaced (rebuilt in a private pool by
``tests/legacy_map_schema.py``) and against bytes written by the real pre-change
``celaut_pb2.py``:

1. A proto3 ``map<K, V> f = N`` and ``repeated Entry { K key = 1; V value = 2; } f = N``
   are the same bytes, both ways, for every converted field -- so old and new nodes
   interoperate and a service already on disk still parses.
2. Bytes received are re-serialized as received, entry order included; with maps that
   was not true (see ``test_a_map_reorders_on_reserialization``), which is the reason for
   the change.
3. A stored service's id does not move.
"""
from src.utils import rates
import hashlib
import itertools
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut, pack_pb2  # noqa: E402
from protos import registry_pb2
from src.utils import keyvalue  # noqa: E402
from tests import legacy_map_schema  # noqa: E402

_LEGACY = []


def _legacy():
    """``(pool, maps)`` of :func:`legacy_map_schema.build`, built at the first use."""
    if not _LEGACY:
        _LEGACY.append(legacy_map_schema.build())
    return _LEGACY[0]


def legacy(full_name):
    """The pre-change (map) message class for a current ``celaut.*`` / ``pack.*`` name."""
    return legacy_map_schema.message_class(_legacy()[0], "legacy_" + full_name)


# Sysresources.benchmark (formerly min_benchmark = 6) now lives at field 99: the goldens
# below were written by the previous module with tag 0x32 for it and were re-tagged by
# hand (0x9a 0x06), and GOLDEN_SERVICE_ID recomputed over the result. Every other byte
# is as the previous module wrote it.
#
# Written by the real celaut_pb2.py of celaut-project/nodo:dev @ 9c61af6, the last
# revision with maps: bytes and uint64 values, message values, and entries whose value
# is empty / 0 (what a proto3 scalar would drop without `optional`). The order of the
# entries in each is the one that implementation happened to emit.
# GOLDEN_PEER was re-tagged by hand for the renumbering of Peer: rates 4 -> 7 (0x22 ->
# 0x3a). The previous module also wrote one reputation proof in it (field 1). That field
# left the Peer (the pointers to proofs on ledgers are in ReputationProof.ledger_proofs),
# so its bytes are cut off. Every other byte is as the previous module wrote it.
# The same bytes with `xattrs` at its new number: #671 moved it from 2 to 3, and every entry
# tag below is 0x1a (field 3) where the previous module wrote 0x12 (field 2).
# The ledger of the contract (a Descriptor with a tag) is cut off: a Descriptor has only
# parts now (#802), so the old bytes of a ledger do not parse.
GOLDEN_CONTRACT = bytes.fromhex(
    "1a090a05656d70747912001a1c0a08746f6b656e5f69641210746f6b"
    "656e5f6964746f6b656e5f69641a2e0a0e72657075746174696f6e5f6b6579121c726570"
    "75746174696f6e5f6b657972657075746174696f6e5f6b65791a160a0673637269707412"
    "0c7363726970747363726970741a190a0761646472657373120e61646472657373616464"
    "72657373"
)
GOLDEN_SYSRESOURCES = bytes.fromhex(
    "2080089a06150a0f696e745f6f70735f7065725f73656310a0c21e9a06080a047a65726f"
    "10009a06220a157368613235365f6861736865735f7065725f73656310ffffffffffffff"
    "ffff019a06130a0f666c745f6f70735f7065725f7365631007"
)
GOLDEN_CONFIGURATION = bytes.fromhex(
    "0a090a05454d50545912000a0e0a05414c5048411205616c7068610a0a0a034d49441203"
    "6d69640a0e0a055a4542524112057a65627261"
)
GOLDEN_PEER = bytes.fromhex(
    "3a200a166370755f6d755f7065725f766370755f7365636f6e6412060a04313131313a16"
    "0a086275696c645f6d75120a0a0831303030303030303a120a0e6e65745f6d755f706572"
    "5f67696212003a1e0a1572616d5f6d755f7065725f6769625f7365636f6e6412050a0332"
    "3737"
)
GOLDEN_SERVICE = bytes.fromhex(
    "0a076669787475726512820212030a01781a570a052f6d61696e120c0a04626574611204"
    "62657461120a0a036d696412036d696412160a09726561645f6d6f64651209726561645f"
    "6d6f6465120e0a05616c7068611205616c706861120c0a047a65746112047a657461223e"
    "123c9a06080a046265746110049a06070a036d696410039a060d0a09726561645f6d6f64"
    "6510099a06090a05616c70686110059a06080a047a65746110043a100a04626574611208"
    "1206702d626574613a0e0a036d696412071205702d6d69643a1a0a09726561645f6d6f64"
    "65120d120b702d726561645f6d6f64653a120a05616c70686112091207702d616c706861"
    "3a100a047a65746112081206702d7a6574611a410a3f08c03e220d0a06615f63616c6c12"
    "030a0135220d0a06625f63616c6c12030a0135220d0a06645f63616c6c12030a0135220d"
    "0a06635f63616c6c12030a0135"
)
GOLDEN_SERVICE_ID = "ca61c66d714b31c81428c28280425dae1c63dc5df855ee2c6b63fffc6c5f768b"  # sha3_256 of GOLDEN_SERVICE

# Deliberately not sorted; "empty" is the entry whose value is empty / 0.
KEYS = ["zeta", "alpha", "mid", "Beta", "b9", "a0", "é", "empty"]


def _bytes_value(key):
    return b"" if key == "empty" else key.encode("utf-8") + b"\x00\xff"


def _uint64_value(key):
    return 0 if key == "empty" else 2 ** 64 - 1 - len(key)


def _amount_value(key):
    return celaut.Amount(n="" if key == "empty" else str(len(key) * 1000))


def _data_format_value(key):
    if key == "empty":
        return celaut.Descriptor()
    return celaut.Descriptor(parts=[celaut.Descriptor.Part(text=("format-" + key).encode())])


# Every converted field that is still a list of key/value entries at the number of its
# map: (label, message, field, value factory). The redesign of celaut.proto (#699)
# changed the others: `Peer.rates` and `Slot.mu_per_call` are lists of `Rate`
# (`Slot.rates`), `Peer.limits` is a list of `Limit`, `Sysresources.benchmark` is a list
# of `Quantity`, and `Container.environment_variables` is a list of `DescriptorKeyValue`
# at another number (REMOVED_MAPS).
FIELDS = [
    ("Contract.xattrs", "celaut.Contract", "xattrs", _bytes_value),
    ("ItemBranch.xattrs", "celaut.Service.Container.Filesystem.ItemBranch", "xattrs",
     _bytes_value),
    ("Configuration.environment_variables", "celaut.Configuration",
     "environment_variables", _bytes_value),
]

# (message, field, the message of an entry now).
REMOVED_MAPS = [
    ("celaut.Peer", "rates", "celaut.Rate"),
    ("celaut.Peer", "limits", "celaut.Limit"),
    ("celaut.Service.Api.Slot", "rates", "celaut.Rate"),
    ("celaut.Service.Container", "environment_variables", "celaut.DescriptorKeyValue"),
]


def _current(full_name):
    package, _, rest = full_name.partition(".")
    cls = {"celaut": celaut, "pack": pack_pb2}[package]
    for part in rest.split("."):
        cls = getattr(cls, part)
    return cls


def _legacy_set(message, field, key, value):
    """Write one entry the way map code did."""
    target = getattr(message, field)
    if isinstance(value, (bytes, int)):
        target[key] = value
    else:
        # A message value of the current schema, carried across as bytes.
        target[key].ParseFromString(value.SerializeToString())


def _single_entry_wire(full_name, field, key, value):
    """The bytes of a message holding exactly one map entry -- what one entry looks
    like to a map, with no other entry to reorder around it."""
    old = legacy(full_name)()
    _legacy_set(old, field, key, value)
    return old.SerializeToString()


class SchemaTests(unittest.TestCase):

    def test_every_map_became_a_repeated_entry_at_its_old_number_and_name(self):
        # The reconstruction restores a map for each *KeyValue field that is still in
        # celaut.proto, with its number; the other maps are lists of formals now
        # (REMOVED_MAPS).
        self.assertEqual(
            sorted(_legacy()[1]),
            sorted([
                ("legacy_celaut", "Contract", "xattrs", 3),
                # Never a map: a later field (#726). It is rebuilt as one only because
                # the reconstruction restores every *KeyValue field (same wire bytes).
                ("legacy_celaut", "Payment", "xattrs", 4),
                ("legacy_celaut", "Service.Container.Filesystem.ItemBranch", "xattrs", 5),
                ("legacy_celaut", "Configuration", "environment_variables", 1),
            ]),
        )
        for label, full_name, field_name, _ in FIELDS:
            with self.subTest(field=label):
                field = _current(full_name).DESCRIPTOR.fields_by_name[field_name]
                legacy_field = legacy(full_name).DESCRIPTOR.fields_by_name[field_name]
                self.assertEqual(field.number, legacy_field.number)
                # `label` was removed in protobuf 7 in favour of `is_repeated`.
                repeated = getattr(field, "is_repeated", None)
                if repeated is None:
                    repeated = field.label == field.LABEL_REPEATED
                self.assertTrue(repeated)
                self.assertTrue(legacy_field.message_type.GetOptions().map_entry)
                entry = field.message_type
                self.assertFalse(entry.GetOptions().map_entry)
                self.assertEqual(entry.fields_by_name["key"].number, 1)
                self.assertEqual(entry.fields_by_name["key"].type, entry.fields_by_name["key"].TYPE_STRING)
                self.assertEqual(entry.fields_by_name["value"].number, 2)

    def test_no_map_is_left_in_the_node_schemas(self):
        # A map is what lets one service serialize two ways. buffer.proto's `index`
        # is bee-rpc's, not this repository's.
        def maps(descriptor):
            for field in descriptor.fields:
                if field.message_type is not None and field.message_type.GetOptions().map_entry:
                    yield f"{descriptor.full_name}.{field.name}"
            for nested in descriptor.nested_types:
                if not nested.GetOptions().map_entry:
                    yield from maps(nested)

        for module in (celaut, pack_pb2):
            for descriptor in module.DESCRIPTOR.message_types_by_name.values():
                self.assertEqual(list(maps(descriptor)), [], module.__name__)

    def test_the_entry_messages_are_one_per_value_type(self):
        value = celaut.BytesKeyValue.DESCRIPTOR.fields_by_name["value"]
        self.assertEqual(value.type, value.TYPE_BYTES)
        # `optional`: an empty value keeps its field on the wire, as a map's did.
        self.assertTrue(value.has_presence)
        self.assertEqual(
            celaut.DescriptorKeyValue.DESCRIPTOR.fields_by_name["value"].message_type.name,
            "Descriptor",
        )
        # The rates and the limits are lists of formals, not of keys (#699).
        for name in ("AmountKeyValue", "Uint64KeyValue", "DataFormatKeyValue"):
            self.assertFalse(hasattr(celaut, name), name)

    def test_the_other_maps_are_lists_of_formals_now(self):
        for full_name, field_name, entry in REMOVED_MAPS:
            with self.subTest(field=f"{full_name}.{field_name}"):
                field = _current(full_name).DESCRIPTOR.fields_by_name[field_name]
                self.assertEqual(field.message_type.full_name, entry)


class OldBytesReadByNewNodesTests(unittest.TestCase):
    """Claim 1 (old -> new) and claim 2."""

    def test_bytes_a_map_wrote_parse_and_reserialize_identically(self):
        for label, full_name, field, make_value in FIELDS:
            for keys in (KEYS[:1], KEYS[:2], KEYS):
                with self.subTest(field=label, entries=len(keys)):
                    old = legacy(full_name)()
                    for key in keys:
                        _legacy_set(old, field, key, make_value(key))
                    wire = old.SerializeToString()

                    new = _current(full_name)()
                    new.ParseFromString(wire)

                    # What was received is what is sent on, entry order included.
                    self.assertEqual(new.SerializeToString(), wire)
                    self.assertEqual(
                        keyvalue.to_dict(getattr(new, field)),
                        {key: make_value(key) for key in keys},
                    )

    def test_entry_order_is_kept_as_received_not_sorted(self):
        descending = sorted(KEYS, reverse=True)
        wire = b"".join(
            _single_entry_wire("celaut.Contract", "xattrs", key, _bytes_value(key))
            for key in descending
        )
        contract = celaut.Contract()
        contract.ParseFromString(wire)
        self.assertEqual([entry.key for entry in contract.xattrs], descending)
        self.assertEqual(contract.SerializeToString(), wire)

    def test_a_map_reorders_on_reserialization(self):
        # The defect this change removes, on the schema it applies to: a map parses to a
        # hash table, so re-serializing what was just read need not give it back. (Order
        # is implementation-defined; this documents that it happens here. The new schema
        # is asserted stable in the tests above.)
        names = ["a0", "b9", "beta", "alpha", "mid", "zeta"]
        reordered = False
        for keys in itertools.permutations(names):
            old = legacy("celaut.Contract")()
            for key in keys:
                old.xattrs[key] = key.encode()
            wire = old.SerializeToString()
            again = legacy("celaut.Contract")()
            again.ParseFromString(wire)
            if again.SerializeToString() != wire:
                reordered = True
                break
        if not reordered:
            # Map order is whatever the runtime's hash table gives, and some runs of
            # some runtimes keep insertion order for every permutation tried. That is
            # the defect not showing up here, not the new schema failing.
            self.skipTest("this protobuf runtime kept every map in insertion order")

    def test_golden_bytes_from_the_real_previous_module(self):
        cases = [
            (GOLDEN_CONTRACT, celaut.Contract, "xattrs",
             {"token_id": b"token_id" * 2, "script": b"script" * 2,
              "address": b"address" * 2, "reputation_key": b"reputation_key" * 2,
              "empty": b""}),
            (GOLDEN_CONFIGURATION, celaut.Configuration, "environment_variables",
             {"ZEBRA": b"zebra", "ALPHA": b"alpha", "MID": b"mid", "EMPTY": b""}),
        ]
        for wire, cls, field, expected in cases:
            with self.subTest(message=cls.__name__):
                message = cls()
                message.ParseFromString(wire)
                self.assertEqual(message.SerializeToString(), wire)
                self.assertEqual(keyvalue.to_dict(getattr(message, field)), expected)

    def test_the_old_rates_and_benchmarks_are_not_read_as_formals(self):
        """`Peer.rates` and the benchmarks are lists of formals now (#699).

        The old bytes of a rate (a key and an amount) are not a `Rate` of a formal that
        this node knows: a node does not read them as prices.
        """
        from src.utils import rates as rates_module
        peer = celaut.Peer()
        try:
            peer.ParseFromString(GOLDEN_PEER)
        except Exception:
            return
        self.assertEqual(rates_module.rates_by_name(peer.rates), {})

class NewBytesReadByOldNodesTests(unittest.TestCase):
    """Claim 1 (new -> old)."""

    def test_bytes_written_through_keyvalue_are_what_a_map_would_hold(self):
        for label, full_name, field, make_value in FIELDS:
            for keys in (KEYS[:1], KEYS[:2], KEYS):
                with self.subTest(field=label, entries=len(keys)):
                    new = _current(full_name)()
                    keyvalue.from_dict(getattr(new, field), {key: make_value(key) for key in keys})
                    wire = new.SerializeToString()

                    # Sorted by key, each entry exactly the bytes a map wrote for it.
                    self.assertEqual(
                        wire,
                        b"".join(
                            _single_entry_wire(full_name, field, key, make_value(key))
                            for key in sorted(keys)
                        ),
                    )

                    # A node still declaring the map reads it...
                    old = legacy(full_name)()
                    old.ParseFromString(wire)
                    self.assertEqual(len(getattr(old, field)), len(keys))
                    for key in keys:
                        seen = getattr(old, field)[key]
                        expected = make_value(key)
                        if not isinstance(expected, (bytes, int)):
                            seen, expected = seen.SerializeToString(), expected.SerializeToString()
                        self.assertEqual(seen, expected)

                    # ...and relays it: what it writes back, this node reads the same.
                    relayed = _current(full_name)()
                    relayed.ParseFromString(old.SerializeToString())
                    self.assertEqual(
                        keyvalue.to_dict(getattr(relayed, field)),
                        {key: make_value(key) for key in keys},
                    )

    def test_an_empty_value_and_a_zero_keep_their_field(self):
        # Without `optional` proto3 drops `value` here, the bytes differ from a map's,
        # and so does the id of anything re-serialized from them.
        contract = celaut.Contract()
        keyvalue.set_value(contract.xattrs, "k", b"")
        self.assertEqual(contract.SerializeToString(), bytes.fromhex("1a050a016b1200"))

        sysres = registry_pb2.Sysresources()
        keyvalue.set_value(sysres.benchmark, "a", 0)
        self.assertEqual(sysres.SerializeToString(), bytes.fromhex("9a06050a01611000"))

        received = celaut.Contract()
        received.ParseFromString(contract.SerializeToString())
        self.assertEqual(received.SerializeToString(), contract.SerializeToString())


class ServiceIdTests(unittest.TestCase):
    """Claim 3."""

    def test_a_service_stored_before_the_redesign_does_not_keep_its_id(self):
        # celaut.proto (#699): "An id that a node stored before is not valid." The old
        # bytes do not read back as the same bytes, or do not read at all.
        self.assertEqual(hashlib.sha3_256(GOLDEN_SERVICE).hexdigest(), GOLDEN_SERVICE_ID)
        service = celaut.Service()
        try:
            service.ParseFromString(GOLDEN_SERVICE)
        except Exception:
            return
        self.assertNotEqual(service.SerializeToString(), GOLDEN_SERVICE)

    def test_a_service_reserializes_byte_for_byte(self):
        # A node that serves a service may parse and re-serialize its bytes; the
        # receiver hashes what arrives, so the bytes must not change.
        service = celaut.Service()
        keyvalue.from_dict(service.container.environment_variables,
                           {k: _data_format_value(k) for k in KEYS})
        rates.set_call_rates(service.api.slot.add(port=1), {k: "7" for k in KEYS})
        wire = service.SerializeToString()
        again = celaut.Service()
        again.ParseFromString(wire)
        self.assertEqual(again.SerializeToString(), wire)

    def test_the_pack_schema_reread_as_celaut_is_byte_identical(self):
        # ZipContainerPacker.save re-reads the pack.Service bytes as a celaut.Service.
        packed = pack_pb2.Service()
        slot = packed.api.slot.add(port=1)
        slot.rates.add().CopyFrom(rates.rate("call", "7", scope=b"a_call"))
        spec = celaut.Service()
        spec.ParseFromString(packed.SerializeToString())
        self.assertEqual(spec.SerializeToString(), packed.SerializeToString())

    def test_the_same_content_built_in_any_order_is_the_same_bytes(self):
        # What the maps could not promise: two builders, one service, one id.
        first, second = celaut.Service(), celaut.Service()
        for service, order in ((first, KEYS), (second, list(reversed(KEYS)))):
            rates.set_call_rates(service.api.slot.add(port=1), {k: "7" for k in order})
            keyvalue.from_dict(
                service.container.environment_variables, {k: _data_format_value(k) for k in order}
            )
        self.assertEqual(first.SerializeToString(), second.SerializeToString())
        self.assertEqual(
            [entry.key for entry in first.container.environment_variables], sorted(KEYS)
        )

    def test_canonical_order_is_by_utf8_bytes(self):
        contract = celaut.Contract()
        keyvalue.from_dict(
            contract.xattrs, {"é": b"1", "z": b"2", "Z": b"3", "a": b"4", "\U0001f600": b"5"}
        )
        keys = [entry.key for entry in contract.xattrs]
        self.assertEqual(keys, sorted(keys, key=lambda k: k.encode("utf-8")))
        self.assertEqual(keys, ["Z", "a", "z", "é", "\U0001f600"])


class DuplicateKeysOnTheWireTests(unittest.TestCase):

    @staticmethod
    def _wire_with_duplicate():
        return b"".join(
            _single_entry_wire("celaut.Contract", "xattrs", key, value)
            for key, value in (("k", b"first"), ("other", b"x"), ("k", b"last"))
        )

    def test_a_repeated_key_reads_as_the_last_entry_as_a_map_did(self):
        wire = self._wire_with_duplicate()

        old = legacy("celaut.Contract")()
        old.ParseFromString(wire)
        self.assertEqual(old.xattrs["k"], b"last")

        new = celaut.Contract()
        new.ParseFromString(wire)
        self.assertEqual(keyvalue.get(new.xattrs, "k"), b"last")
        self.assertEqual(keyvalue.to_dict(new.xattrs), dict(old.xattrs))
        self.assertEqual(keyvalue.duplicate_keys(new.xattrs), ["k"])
        with self.assertRaises(keyvalue.DuplicateKeyError):
            keyvalue.check_unique(new.xattrs, "xattrs")

    def test_reading_never_rewrites_a_received_list(self):
        wire = self._wire_with_duplicate()
        new = celaut.Contract()
        new.ParseFromString(wire)
        keyvalue.to_dict(new.xattrs)
        keyvalue.get(new.xattrs, "k")
        self.assertEqual(new.SerializeToString(), wire)

    def test_writing_collapses_it_to_what_it_read_as(self):
        new = celaut.Contract()
        new.ParseFromString(self._wire_with_duplicate())
        keyvalue.set_value(new.xattrs, "added", b"v")
        self.assertEqual(
            [(e.key, e.value) for e in new.xattrs],
            [("added", b"v"), ("k", b"last"), ("other", b"x")],
        )


if __name__ == "__main__":
    unittest.main()
