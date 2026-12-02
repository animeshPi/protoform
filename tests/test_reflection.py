"""
Verifies protoform.reflection's FileDescriptorSet generation against the
real google.protobuf runtime as oracle -- the same discipline as every
other phase, applied to the newest subsystem.

The full end-to-end proof (a live server with reflection enabled, served
via the official grpcio-reflection package, discovered and called by
both a hand-rolled "cold" reflection client AND real grpcurl with zero
prior schema knowledge) lives in interop/ as a manual check, same reason
the cross-language gRPC check isn't an automated pytest test: it needs a
live server process and, for the grpcurl run, an external binary.
"""

from enum import IntEnum

import pytest
from google.protobuf import descriptor_pb2

from protoform.reflection import build_file_descriptor_set
from protoform.schema import DOUBLE, INT32, Field, Message
from protoform.service import Service, rpc


class Status(IntEnum):
    UNKNOWN = 0
    ACTIVE = 1


class Address(Message):
    city: str = Field(1)


class Person(Message):
    id: int = Field(1, type=INT32)
    name: str = Field(2)
    status: Status = Field(3)
    address: Address = Field(4)
    score: float = Field(5, type=DOUBLE)
    tags: list[str] = Field(6)


class PersonService(Service, package="testapp"):
    @rpc
    async def get_person(self, request: Person) -> Person:
        return request


def _parse(data: bytes) -> descriptor_pb2.FileDescriptorSet:
    fds = descriptor_pb2.FileDescriptorSet()
    fds.ParseFromString(data)  # the oracle check: does the REAL runtime accept this?
    return fds


def test_real_protobuf_runtime_parses_generated_bytes_without_error():
    data = build_file_descriptor_set("testapp", [Person])
    _parse(data)  # just must not raise


def test_field_names_numbers_types_match_schema():
    fds = _parse(build_file_descriptor_set("testapp", [Person]))
    file = fds.file[0]
    person = next(m for m in file.message_type if m.name == "Person")
    by_name = {f.name: f for f in person.field}

    assert by_name["id"].number == 1
    assert by_name["id"].type == descriptor_pb2.FieldDescriptorProto.TYPE_INT32
    assert by_name["name"].type == descriptor_pb2.FieldDescriptorProto.TYPE_STRING
    assert by_name["score"].type == descriptor_pb2.FieldDescriptorProto.TYPE_DOUBLE
    assert by_name["tags"].label == descriptor_pb2.FieldDescriptorProto.LABEL_REPEATED
    assert by_name["tags"].type == descriptor_pb2.FieldDescriptorProto.TYPE_STRING


def test_nested_message_and_enum_fields_get_qualified_type_names():
    fds = _parse(build_file_descriptor_set("testapp", [Person]))
    file = fds.file[0]
    person = next(m for m in file.message_type if m.name == "Person")
    by_name = {f.name: f for f in person.field}

    assert by_name["address"].type == descriptor_pb2.FieldDescriptorProto.TYPE_MESSAGE
    assert by_name["address"].type_name == ".testapp.Address"
    assert by_name["status"].type == descriptor_pb2.FieldDescriptorProto.TYPE_ENUM
    assert by_name["status"].type_name == ".testapp.Status"


def test_transitively_referenced_types_are_included_without_being_listed_explicitly():
    """Only Person was passed in -- Address and Status must still appear,
    discovered via the BFS over Person's own fields."""
    fds = _parse(build_file_descriptor_set("testapp", [Person]))
    file = fds.file[0]
    message_names = {m.name for m in file.message_type}
    enum_names = {e.name for e in file.enum_type}

    assert "Address" in message_names
    assert "Status" in enum_names


def test_enum_values_match():
    fds = _parse(build_file_descriptor_set("testapp", [Person]))
    file = fds.file[0]
    status_enum = next(e for e in file.enum_type if e.name == "Status")
    values = {v.name: v.number for v in status_enum.value}
    assert values == {"UNKNOWN": 0, "ACTIVE": 1}


def test_service_and_method_descriptors_match():
    fds = _parse(build_file_descriptor_set("testapp", [Person], [PersonService]))
    file = fds.file[0]
    service = file.service[0]
    assert service.name == "PersonService"
    method = service.method[0]
    assert method.name == "get_person"
    assert method.input_type == ".testapp.Person"
    assert method.output_type == ".testapp.Person"
    assert method.client_streaming is False
    assert method.server_streaming is False


def test_syntax_is_proto3():
    fds = _parse(build_file_descriptor_set("testapp", [Person]))
    assert fds.file[0].syntax == "proto3"


# ---- audit regressions: cases that used to produce a wrong descriptor
#      silently. Each was reproduced by a probe before being fixed. ----


def _make_dup(field_name: str):
    """Two *different* classes that share the bare name 'Dup'."""

    class Dup(Message):
        pass

    ns = {"Field": Field, "INT32": INT32, "Message": Message}
    exec(f"class Dup(Message):\n    {field_name}: int = Field(1, type=INT32)\n", ns)
    return ns["Dup"]


def test_two_different_classes_with_the_same_name_raise_instead_of_one_vanishing():
    """Used to keep an arbitrary one and drop the other with no error."""
    with pytest.raises(ValueError, match="both named 'Dup'"):
        build_file_descriptor_set("testapp", [_make_dup("a"), _make_dup("b")])


def test_listing_the_same_class_twice_is_fine():
    build_file_descriptor_set("testapp", [Person, Person])


def test_reaching_a_class_by_two_paths_is_fine():
    """Address is reachable via Person AND listed directly: same class, no clash."""
    fds = _parse(build_file_descriptor_set("testapp", [Person, Address]))
    assert [m.name for m in fds.file[0].message_type].count("Address") == 1


def test_service_package_must_match_descriptor_package():
    """Used to build a descriptor naming one package while the server
    actually served /testapp.PersonService/... -- a reflection client would
    call a path that doesn't exist."""
    with pytest.raises(ValueError, match="package"):
        build_file_descriptor_set("some_other_pkg", [Person], [PersonService])


def test_message_and_enum_with_the_same_name_raise():
    class Status2(IntEnum):  # noqa: N801
        UNKNOWN = 0

    Status2.__name__ = "Person"  # clash with the message named Person

    class Holder(Message):
        p: Person = Field(1)
        s: Status2 = Field(2)

    with pytest.raises(ValueError, match="enum"):
        build_file_descriptor_set("testapp", [Holder])
