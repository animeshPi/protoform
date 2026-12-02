"""
A protoform Message description of the subset of google/protobuf/
descriptor.proto we actually need to emit -- used to serialize real,
standard FileDescriptorProto/FileDescriptorSet bytes WITHOUT taking a
runtime dependency on the `protobuf` package.

Every field number and enum value below was read directly off the real
google.protobuf.descriptor_pb2 module at build time, not recalled from
memory -- these numbers are part of protobuf's own stable wire contract,
so getting even one wrong would silently produce bytes that look fine
until a real consumer (protoc, grpcurl) chokes on them.

Deliberately not the Message class from protoform.schema: these are
flat-encoded by hand in converter.py instead, mirroring the exact field
numbers below, because a few shapes here (self-referential
DescriptorProto.nested_type, the Label/Type enums as plain ints rather
than IntEnum) are simpler to hand-encode than to route through the
Field()/ambiguous-int-hint machinery for a one-off internal use. This
file is the authoritative field-number reference the converter encodes
against; keep them in sync if this ever changes.
"""

# --- FieldDescriptorProto.Type (confirmed against descriptor_pb2) ---
TYPE_DOUBLE = 1
TYPE_FLOAT = 2
TYPE_INT64 = 3
TYPE_UINT64 = 4
TYPE_INT32 = 5
TYPE_BOOL = 8
TYPE_STRING = 9
TYPE_MESSAGE = 11
TYPE_BYTES = 12
TYPE_UINT32 = 13
TYPE_ENUM = 14
TYPE_SINT32 = 17
TYPE_SINT64 = 18

# --- FieldDescriptorProto.Label ---
LABEL_OPTIONAL = 1
LABEL_REQUIRED = 2
LABEL_REPEATED = 3

# --- field numbers, by message ---

FILE_DESCRIPTOR_PROTO = {
    "name": 1, "package": 2, "message_type": 4, "enum_type": 5, "service": 6, "syntax": 12,
}
DESCRIPTOR_PROTO = {
    "name": 1, "field": 2, "nested_type": 3, "enum_type": 4, "options": 7,
}
FIELD_DESCRIPTOR_PROTO = {
    "name": 1, "number": 3, "label": 4, "type": 5, "type_name": 6,
}
ENUM_DESCRIPTOR_PROTO = {"name": 1, "value": 2}
ENUM_VALUE_DESCRIPTOR_PROTO = {"name": 1, "number": 2}
SERVICE_DESCRIPTOR_PROTO = {"name": 1, "method": 2}
METHOD_DESCRIPTOR_PROTO = {
    "name": 1, "input_type": 2, "output_type": 3,
    "client_streaming": 5, "server_streaming": 6,
}
MESSAGE_OPTIONS = {"map_entry": 7}
FILE_DESCRIPTOR_SET = {"file": 1}
