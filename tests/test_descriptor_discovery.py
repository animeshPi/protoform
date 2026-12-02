"""
module= auto-discovery for build_file_descriptor_set.

The rule under test: discovery describes what a module DEFINES, not what it
can merely see. Everything here is checked by parsing the output with the
real google.protobuf runtime, same oracle as the rest of the reflection tests.
"""

import types

import pytest
from google.protobuf import descriptor_pb2

import _schema_fixture
from _schema_fixture import Order, OrderService, Receipt
from _schema_fixture_other import Shared, Unrelated
from protoform.reflection import build_file_descriptor_set


def _parse(data: bytes) -> descriptor_pb2.FileDescriptorProto:
    fds = descriptor_pb2.FileDescriptorSet()
    fds.ParseFromString(data)
    return fds.file[0]


def _message_names(data: bytes) -> list[str]:
    return [m.name for m in _parse(data).message_type]


def test_discovery_finds_messages_and_services_defined_in_the_module():
    file = _parse(build_file_descriptor_set("fixture_pkg", module=_schema_fixture))
    names = {m.name for m in file.message_type}
    assert {"Order", "Receipt"} <= names
    assert [s.name for s in file.service] == ["OrderService"]


def test_imported_class_that_is_referenced_is_included_via_reachability():
    """Order has a Shared field, so Shared has to be in the file or the
    descriptor would reference a type it doesn't define."""
    names = _message_names(build_file_descriptor_set("fixture_pkg", module=_schema_fixture))
    assert "Shared" in names


def test_imported_class_that_is_not_referenced_is_excluded():
    """Unrelated is visible in the module's namespace but isn't part of its
    schema. Including it would re-export another module's types."""
    names = _message_names(build_file_descriptor_set("fixture_pkg", module=_schema_fixture))
    assert "Unrelated" not in names


def test_alias_to_a_class_does_not_duplicate_or_raise():
    names = _message_names(build_file_descriptor_set("fixture_pkg", module=_schema_fixture))
    assert names.count("Order") == 1


def test_discovery_matches_explicit_listing_byte_for_byte():
    """module= is convenience over the explicit form, not a different
    encoding. Same classes, same order -> identical bytes."""
    discovered = build_file_descriptor_set("fixture_pkg", module=_schema_fixture)
    explicit = build_file_descriptor_set(
        "fixture_pkg", [Order, Receipt], [OrderService]
    )
    assert discovered == explicit


def test_output_is_deterministic():
    a = build_file_descriptor_set("fixture_pkg", module=_schema_fixture)
    b = build_file_descriptor_set("fixture_pkg", module=_schema_fixture)
    assert a == b


# ---- refusing ambiguous or empty input ----


def test_module_and_explicit_messages_together_are_refused():
    with pytest.raises(ValueError, match="not both"):
        build_file_descriptor_set("fixture_pkg", [Order], module=_schema_fixture)


def test_module_and_explicit_services_together_are_refused():
    with pytest.raises(ValueError, match="not both"):
        build_file_descriptor_set("fixture_pkg", services=[OrderService], module=_schema_fixture)


def test_module_defining_nothing_is_refused():
    empty = types.ModuleType("empty_schema")
    with pytest.raises(ValueError, match="no Message or Service classes"):
        build_file_descriptor_set("fixture_pkg", module=empty)


def test_module_that_only_imports_classes_is_refused_not_silently_empty():
    """The failure mode this guards: a module that just re-exports classes
    looks populated but defines nothing, and would otherwise produce an
    empty descriptor with no complaint."""
    reexport = types.ModuleType("reexport_only")
    reexport.Shared = Shared
    reexport.Unrelated = Unrelated
    with pytest.raises(ValueError, match="only imported"):
        build_file_descriptor_set("fixture_pkg", module=reexport)


def test_no_arguments_at_all_is_refused():
    with pytest.raises(ValueError, match="nothing to describe"):
        build_file_descriptor_set("fixture_pkg")
