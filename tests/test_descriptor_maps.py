"""
Map fields in generated descriptors.

A dict[str, int] field must come out as what protoc itself derives from
`map<string, int32> x = N;`: a repeated field of a synthesized nested
`XEntry` message with options.map_entry=true. Checked three ways:

  1. structure, by parsing with the real google.protobuf runtime;
  2. against protoc's own descriptor for an equivalent hand-written .proto
     (byte-compared after parsing, field by field);
  3. behaviour: a class generated from OUR descriptor must read and write
     the same bytes as protoform's own to_bytes()/from_bytes().
"""

import shutil
import subprocess
import sys

import pytest
from google.protobuf import descriptor_pb2

from protoform.reflection import build_file_descriptor_set
from protoform.schema import INT32, INT64, SINT32, Field, Message


class Inventory(Message):
    name: str = Field(1)
    stock_levels: dict[str, int] = Field(2)
    reserved: dict[str, int] = Field(3)


def _file(data: bytes) -> descriptor_pb2.FileDescriptorProto:
    fds = descriptor_pb2.FileDescriptorSet()
    fds.ParseFromString(data)
    return fds.file[0]


def _inventory(file):
    return next(m for m in file.message_type if m.name == "Inventory")


def test_map_field_is_repeated_message_pointing_at_the_entry_type():
    m = _inventory(_file(build_file_descriptor_set("shop", [Inventory])))
    f = next(f for f in m.field if f.name == "stock_levels")
    assert f.number == 2
    assert f.label == descriptor_pb2.FieldDescriptorProto.LABEL_REPEATED
    assert f.type == descriptor_pb2.FieldDescriptorProto.TYPE_MESSAGE
    assert f.type_name == ".shop.Inventory.StockLevelsEntry"


def test_entry_type_is_nested_with_key_1_value_2_and_map_entry_option():
    m = _inventory(_file(build_file_descriptor_set("shop", [Inventory])))
    entry = next(n for n in m.nested_type if n.name == "StockLevelsEntry")
    assert entry.options.map_entry is True
    key, value = entry.field
    assert (key.name, key.number, key.type) == (
        "key",
        1,
        descriptor_pb2.FieldDescriptorProto.TYPE_STRING,
    )
    assert (value.name, value.number, value.type) == (
        "value",
        2,
        descriptor_pb2.FieldDescriptorProto.TYPE_INT32,
    )
    assert (
        key.label == value.label == descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL
    )


def test_each_map_field_gets_its_own_entry_type():
    m = _inventory(_file(build_file_descriptor_set("shop", [Inventory])))
    assert [n.name for n in m.nested_type] == ["StockLevelsEntry", "ReservedEntry"]


def test_message_without_maps_has_no_nested_types():
    class Plain(Message):
        x: int = Field(1, type=INT32)

    m = next(
        m
        for m in _file(build_file_descriptor_set("shop", [Plain])).message_type
        if m.name == "Plain"
    )
    assert len(m.nested_type) == 0


def test_no_package_qualifies_the_entry_without_a_leading_dot_package():
    m = _inventory(_file(build_file_descriptor_set("", [Inventory])))
    f = next(f for f in m.field if f.name == "stock_levels")
    assert f.type_name == ".Inventory.StockLevelsEntry"


@pytest.mark.parametrize(
    "field_name, entry",
    [
        ("counts", "CountsEntry"),
        ("stock_levels", "StockLevelsEntry"),
        ("a_b_c", "ABCEntry"),
        ("x1_y2", "X1Y2Entry"),
        ("_lead", "LeadEntry"),
        ("trail_", "TrailEntry"),
        ("double__under", "DoubleUnderEntry"),
        ("camelCase", "CamelCaseEntry"),
    ],
)
def test_entry_name_follows_protocs_rule(field_name, entry):
    from protoform.reflection.converter import _map_entry_name

    assert _map_entry_name(field_name) == entry


def test_two_map_fields_that_collapse_to_one_entry_name_are_refused():
    class Clash(Message):
        my_map: dict[str, int] = Field(1)
        myMap: dict[str, int] = Field(2)  # noqa: N815

    with pytest.raises(ValueError, match="MyMapEntry"):
        build_file_descriptor_set("shop", [Clash])


# ---- a hint on a dict field describes the VALUE; dict[str, int] with no
#      hint stays int32 for backward compatibility ----


@pytest.mark.parametrize(
    "hint, wire_type",
    [
        (INT64, descriptor_pb2.FieldDescriptorProto.TYPE_INT64),
        (SINT32, descriptor_pb2.FieldDescriptorProto.TYPE_SINT32),
        (INT32, descriptor_pb2.FieldDescriptorProto.TYPE_INT32),
    ],
)
def test_value_hint_is_reflected_in_the_entry_type(hint, wire_type):
    class Hinted(Message):
        m: dict[str, int] = Field(1, type=hint)

    file = _file(build_file_descriptor_set("shop", [Hinted]))
    entry = file.message_type[0].nested_type[0]
    assert entry.field[1].type == wire_type


# ---- oracle 1: protoc's own descriptor for the equivalent .proto ----

needs_protoc = pytest.mark.skipif(
    shutil.which("protoc") is None, reason="protoc not installed"
)

_PROTO = """
syntax = "proto3";
package shop;
message Inventory {
  string name = 1;
  map<string, int32> stock_levels = 2;
  map<string, int32> reserved = 3;
}
"""


@needs_protoc
def test_matches_what_protoc_derives_from_a_handwritten_map_field(tmp_path):
    (tmp_path / "shop.proto").write_text(_PROTO)
    out = tmp_path / "ref.protoset"
    r = subprocess.run(
        [
            "protoc",
            f"--proto_path={tmp_path}",
            f"--descriptor_set_out={out}",
            "shop.proto",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    ref = _inventory(_file(out.read_bytes()))
    ours = _inventory(_file(build_file_descriptor_set("shop", [Inventory])))

    def strip_json(
        m,
    ):  # protoc fills json_name; we don't emit it, and it isn't wire-relevant
        m = type(m).FromString(m.SerializeToString())
        for f in m.field:
            f.ClearField("json_name")
        for n in m.nested_type:
            for f in n.field:
                f.ClearField("json_name")
        return m

    assert strip_json(ours) == strip_json(ref)


# ---- oracle 2: code generated FROM our descriptor agrees with our bytes ----


@needs_protoc
def test_class_generated_from_our_descriptor_roundtrips_our_bytes(tmp_path):
    (tmp_path / "shop.protoset").write_bytes(
        build_file_descriptor_set("shop", [Inventory])
    )
    r = subprocess.run(
        [
            "protoc",
            f"--descriptor_set_in={tmp_path / 'shop.protoset'}",
            f"--python_out={tmp_path}",
            "shop.proto",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr

    # Run the generated module in a subprocess so its descriptor pool can't
    # collide with any other generated module loaded in this test process.
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import shop_pb2;"
        "m = shop_pb2.Inventory(); m.name = 'w'; m.stock_levels['a'] = 3; m.stock_levels['neg'] = -7;"
        "sys.stdout.write(m.SerializeToString(deterministic=True).hex())"
    )
    g = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)], capture_output=True, text=True
    )
    assert g.returncode == 0, g.stderr
    theirs = bytes.fromhex(g.stdout)

    # Decode THEIR bytes with protoform, and ours with the generated class.
    decoded = Inventory.from_bytes(theirs)
    assert decoded.name == "w"
    assert decoded.stock_levels == {"a": 3, "neg": -7}

    ours = Inventory(name="w", stock_levels={"a": 3, "neg": -7}).to_bytes()
    check = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import shop_pb2;"
        "m = shop_pb2.Inventory(); m.ParseFromString(bytes.fromhex(sys.argv[2]));"
        "sys.stdout.write(repr((m.name, sorted(m.stock_levels.items()))))"
    )
    c = subprocess.run(
        [sys.executable, "-c", check, str(tmp_path), ours.hex()],
        capture_output=True,
        text=True,
    )
    assert c.returncode == 0, c.stderr
    assert c.stdout == "('w', [('a', 3), ('neg', -7)])"


# ---- regression: negative map values used to decode as huge unsigned ints
#      (found by the oracle test above; protoform's own round trip had the
#      same bug, so no earlier test noticed) ----


def test_negative_map_values_survive_a_protoform_round_trip():
    original = Inventory(
        name="w", stock_levels={"a": 3, "neg": -7, "min": -(2**31), "max": 2**31 - 1}
    )
    assert (
        Inventory.from_bytes(original.to_bytes()).stock_levels == original.stock_levels
    )
