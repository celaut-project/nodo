"""protos/pack.proto does not drift from contract/celaut.proto.

pack.Service and pack.Service.Container are the packed form of celaut.Service and
celaut.Service.Container. Both must have the same field numbers, names, labels and
types. One documented exception exists: celaut Container.filesystem is bytes, and the
pack field with the same number and name is the typed view of those bytes.
"""
import unittest

try:
    from google.protobuf.descriptor import FieldDescriptor as F
    from protos import celaut_pb2 as celaut
    from protos import pack_pb2 as pack
except ImportError as error:  # the generated modules or the protobuf runtime are missing
    raise unittest.SkipTest(f"protos.pack_pb2 is not importable: {error}")

CONTAINER_FILESYSTEM = "filesystem"
CONTAINER_FILESYSTEM_TYPE = "celaut.Service.Container.Filesystem"


def _label(field):
    return "repeated" if field.label == F.LABEL_REPEATED else "optional"


# pack.Service holds the packed container, the typed view of celaut.Service.Container.
PACKED_NAMES = {"pack.Service.Container": "celaut.Service.Container"}


def _message_name(field):
    return field.message_type.full_name if field.message_type else None


class PackProtoSyncTest(unittest.TestCase):
    def _compare(self, pack_message, celaut_message, allowed_typed_bytes=()):
        pack_fields = {f.number: f for f in pack_message.DESCRIPTOR.fields}
        celaut_fields = {f.number: f for f in celaut_message.DESCRIPTOR.fields}
        where = f"{pack_message.DESCRIPTOR.full_name} against {celaut_message.DESCRIPTOR.full_name}"
        self.assertEqual(sorted(pack_fields), sorted(celaut_fields), f"field numbers differ: {where}")
        for number, celaut_field in celaut_fields.items():
            pack_field = pack_fields[number]
            at = f"{where}, field {number}"
            self.assertEqual(pack_field.name, celaut_field.name, f"name differs: {at}")
            self.assertEqual(_label(pack_field), _label(celaut_field), f"label differs: {at}")
            if celaut_field.name in allowed_typed_bytes:
                self.assertEqual(celaut_field.type, F.TYPE_BYTES, f"celaut field is not bytes: {at}")
                self.assertEqual(pack_field.type, F.TYPE_MESSAGE, f"pack field is not a message: {at}")
                self.assertEqual(_message_name(pack_field), CONTAINER_FILESYSTEM_TYPE,
                                 f"typed view has another message: {at}")
                continue
            self.assertEqual(pack_field.type, celaut_field.type, f"type differs: {at}")
            pack_type = _message_name(pack_field)
            self.assertEqual(PACKED_NAMES.get(pack_type, pack_type), _message_name(celaut_field),
                             f"message type differs: {at}")

    def test_service_has_the_fields_of_celaut_service(self):
        self._compare(pack.Service, celaut.Service)

    def test_container_has_the_fields_of_celaut_container(self):
        self._compare(pack.Service.Container, celaut.Service.Container,
                      allowed_typed_bytes=(CONTAINER_FILESYSTEM,))

    def test_container_of_pack_service_is_the_packed_one(self):
        field = pack.Service.DESCRIPTOR.fields_by_name["container"]
        self.assertEqual(_message_name(field), "pack.Service.Container")


if __name__ == "__main__":
    unittest.main()
