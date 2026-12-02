"""
General map<K, V> support, plus singular/repeated `bytes` fields.

Oracle: the real google.protobuf runtime, running code that protoc generates
from MAPS_PROTO below (compiled at test time with grpc_tools, so the test
needs no system protoc and no checked-in generated file).

What is compared:
  * single-entry maps: protoform's bytes == the oracle's bytes, exactly;
  * multi-entry maps: wire order is unspecified, so each side must parse the
    other's bytes to the same dict;
  * entries that omit their key or value, duplicate keys, unknown fields;
  * the descriptor protoform generates for the same schema == the one protoc
    derives from the .proto, and code generated from OUR descriptor reads
    protoform's bytes the same way the oracle does.
"""

import importlib
import subprocess
import sys
from enum import IntEnum

import pytest
from google.protobuf import descriptor_pb2, json_format
from hypothesis import given, settings
from hypothesis import strategies as st

from protoform.reflection import build_file_descriptor_set
from protoform.schema import (
    DOUBLE,
    FLOAT,
    INT32,
    INT64,
    SINT32,
    SINT64,
    UINT32,
    UINT64,
    Field,
    Message,
)

MAPS_PROTO = """
syntax = "proto3";
package mapsgen;

enum Color { COLOR_UNSPECIFIED = 0; RED = 1; BLUE = 2; }
message Item { string label = 1; }

message M {
  map<string, string> s2s = 1;
  map<string, bytes> s2b = 2;
  map<string, bool> s2bool = 3;
  map<string, int64> s2i64 = 4;
  map<string, sint32> s2s32 = 5;
  map<string, uint64> s2u64 = 6;
  map<string, double> s2d = 7;
  map<string, float> s2f = 8;
  map<string, Color> s2e = 9;
  map<string, Item> s2m = 10;
  map<int32, string> i32 = 11;
  map<int64, string> i64 = 12;
  map<uint32, string> u32 = 13;
  map<uint64, string> u64 = 14;
  map<sint32, string> sx32 = 15;
  map<sint64, string> sx64 = 16;
  map<bool, string> b2s = 17;
  bytes blob = 18;
  repeated bytes blobs = 19;
  map<string, int32> s2i32 = 20;
}
"""


class Color(IntEnum):
    COLOR_UNSPECIFIED = 0
    RED = 1
    BLUE = 2


class Item(Message):
    label: str = Field(1)


class M(Message):
    s2s: dict[str, str] = Field(1)
    s2b: dict[str, bytes] = Field(2)
    s2bool: dict[str, bool] = Field(3)
    s2i64: dict[str, int] = Field(4, type=INT64)
    s2s32: dict[str, int] = Field(5, type=SINT32)
    s2u64: dict[str, int] = Field(6, type=UINT64)
    s2d: dict[str, float] = Field(7, type=DOUBLE)
    s2f: dict[str, float] = Field(8, type=FLOAT)
    s2e: dict[str, Color] = Field(9)
    s2m: dict[str, Item] = Field(10)
    i32: dict[int, str] = Field(11, key_type=INT32)
    i64: dict[int, str] = Field(12, key_type=INT64)
    u32: dict[int, str] = Field(13, key_type=UINT32)
    u64: dict[int, str] = Field(14, key_type=UINT64)
    sx32: dict[int, str] = Field(15, key_type=SINT32)
    sx64: dict[int, str] = Field(16, key_type=SINT64)
    b2s: dict[bool, str] = Field(17)
    blob: bytes = Field(18)
    blobs: list[bytes] = Field(19)
    s2i32: dict[str, int] = Field(20)  # no type=: the historical int32 default


@pytest.fixture(scope="module")
def oracle(tmp_path_factory):
    from grpc_tools import protoc

    d = tmp_path_factory.mktemp("mapsgen")
    (d / "mapsgen.proto").write_text(MAPS_PROTO)
    rc = protoc.main(
        [
            "protoc",
            f"-I{d}",
            f"--python_out={d}",
            f"--descriptor_set_out={d / 'ref.protoset'}",
            str(d / "mapsgen.proto"),
        ]
    )
    assert rc == 0
    sys.path.insert(0, str(d))
    try:
        module = importlib.import_module("mapsgen_pb2")
    finally:
        sys.path.remove(str(d))
    module.REF_PROTOSET = d / "ref.protoset"
    module.DIR = d
    return module


# ---- strategies per field: (name, key strategy, value strategy) ----

_text = st.text(max_size=12)
_i32 = st.integers(-(2**31), 2**31 - 1)
_i64 = st.integers(-(2**63), 2**63 - 1)
_u32 = st.integers(0, 2**32 - 1)
_u64 = st.integers(0, 2**64 - 1)
_f32 = st.floats(width=32, allow_nan=False)
_f64 = st.floats(allow_nan=False)
_item = st.builds(Item, label=_text)

CASES = [
    ("s2s", _text, _text),
    ("s2b", _text, st.binary(max_size=12)),
    ("s2bool", _text, st.booleans()),
    ("s2i64", _text, _i64),
    ("s2s32", _text, _i32),
    ("s2u64", _text, _u64),
    ("s2d", _text, _f64),
    ("s2f", _text, _f32),
    (
        "s2e",
        _text,
        st.sampled_from([0, 1, 2, 7]),
    ),  # 7 is an enum value the schema doesn't know
    ("s2m", _text, _item),
    ("i32", _i32, _text),
    ("i64", _i64, _text),
    ("u32", _u32, _text),
    ("u64", _u64, _text),
    ("sx32", _i32, _text),
    ("sx64", _i64, _text),
    ("b2s", st.booleans(), _text),
    ("s2i32", _text, _i32),
]
IDS = [c[0] for c in CASES]


def _oracle_with(oracle, name, mapping):
    m = oracle.M()
    target = getattr(m, name)
    for k, v in mapping.items():
        if isinstance(v, Item):
            target[k].label = v.label
        else:
            target[k] = v
    return m


@pytest.mark.parametrize("name, keys, values", CASES, ids=IDS)
@settings(max_examples=40, deadline=None)
@given(data=st.data())
def test_single_entry_bytes_match_the_oracle_exactly(oracle, name, keys, values, data):
    mapping = data.draw(st.dictionaries(keys, values, max_size=1))
    ours = M(**{name: mapping}).to_bytes()
    assert ours == _oracle_with(oracle, name, mapping).SerializeToString()


@pytest.mark.parametrize("name, keys, values", CASES, ids=IDS)
@settings(max_examples=40, deadline=None)
@given(data=st.data())
def test_multi_entry_maps_cross_parse_in_both_directions(
    oracle, name, keys, values, data
):
    mapping = data.draw(st.dictionaries(keys, values, max_size=5))

    # ours -> theirs
    parsed = oracle.M()
    parsed.ParseFromString(M(**{name: mapping}).to_bytes())
    assert len(getattr(parsed, name)) == len(mapping)
    theirs_as_dict = {
        k: (Item(label=v.label) if isinstance(v, oracle.Item) else v)
        for k, v in getattr(parsed, name).items()
    }
    assert theirs_as_dict == mapping

    # theirs -> ours
    wire = _oracle_with(oracle, name, mapping).SerializeToString()
    assert getattr(M.from_bytes(wire), name) == mapping


# ---- bytes fields (a gap found while building this: `bytes` fields on a
#      Message had no encode/decode branch at all) ----


@settings(max_examples=60, deadline=None)
@given(blob=st.binary(max_size=20), blobs=st.lists(st.binary(max_size=8), max_size=5))
def test_bytes_fields_match_the_oracle(oracle, blob, blobs):
    ours = M(blob=blob, blobs=blobs).to_bytes()
    theirs = oracle.M(blob=blob, blobs=blobs).SerializeToString()
    assert ours == theirs
    back = M.from_bytes(theirs)
    assert back.blob == blob and back.blobs == blobs


# ---- entries that are incomplete or odd on the wire ----


def _entry(field_number: int, *inner: bytes) -> bytes:
    body = b"".join(inner)
    return bytes([(field_number << 3) | 2, len(body)]) + body


KEY_A = b"\x0a\x01a"  # field 1 (string key) = "a"
VAL_B = b"\x12\x01b"  # field 2 (string value) = "b"


def test_entry_missing_its_value_decodes_to_the_default():
    assert M.from_bytes(_entry(1, KEY_A)).s2s == {"a": ""}


def test_entry_missing_its_key_decodes_to_the_default_key():
    assert M.from_bytes(_entry(1, VAL_B)).s2s == {"": "b"}


def test_message_valued_entry_missing_its_value_is_an_empty_message():
    assert M.from_bytes(_entry(10, KEY_A)).s2m == {"a": Item()}


def test_missing_int_value_is_zero_and_missing_enum_is_the_zero_member():
    assert M.from_bytes(_entry(4, KEY_A)).s2i64 == {"a": 0}
    assert M.from_bytes(_entry(9, KEY_A)).s2e == {"a": Color.COLOR_UNSPECIFIED}


def test_empty_entry_is_the_default_key_and_default_value():
    assert M.from_bytes(_entry(1)).s2s == {"": ""}


def test_duplicate_keys_later_entry_wins(oracle):
    wire = _entry(1, KEY_A, VAL_B) + _entry(1, KEY_A, b"\x12\x01c")
    assert M.from_bytes(wire).s2s == {"a": "c"}
    parsed = oracle.M()
    parsed.ParseFromString(wire)
    assert dict(parsed.s2s) == {"a": "c"}


def test_unknown_field_inside_an_entry_is_skipped():
    unknown = b"\x18\x07"  # field 3, varint 7
    assert M.from_bytes(_entry(1, KEY_A, unknown, VAL_B)).s2s == {"a": "b"}


def test_entry_value_with_the_wrong_wire_type_is_ignored_not_misread():
    wrong = b"\x10\x05"  # field 2 as a varint, where a string (LEN) is expected
    assert M.from_bytes(_entry(1, KEY_A, wrong)).s2s == {"a": ""}


def test_unknown_enum_value_in_a_map_survives():
    assert M.from_bytes(M(s2e={"x": 7}).to_bytes()).s2e == {"x": 7}


def test_zero_valued_entries_are_still_written():
    """Unlike a plain field, a map entry's value is never omitted at its
    default: the entry is present, with its value, even for 0 and ''."""
    assert M(s2i64={"a": 0}).to_bytes() == _entry(4, KEY_A, b"\x10\x00")
    assert M(s2s={"a": ""}).to_bytes() == _entry(1, KEY_A, b"\x12\x00")


def test_negative_and_extreme_int_values_round_trip():
    m = M(s2i64={"lo": -(2**63), "hi": 2**63 - 1, "neg": -1}, s2s32={"z": -5})
    back = M.from_bytes(m.to_bytes())
    assert back.s2i64 == m.s2i64 and back.s2s32 == m.s2s32


# ---- what is refused, and when ----


def _schema_error(annotation, **field_kwargs):
    class Bad(Message):
        m: annotation = Field(1, **field_kwargs)

    with pytest.raises(TypeError) as e:
        Bad._ensure_schema()
    return str(e.value)


def test_float_keys_are_refused():
    assert "keys" in _schema_error(dict[float, str], key_type=DOUBLE)


def test_bytes_keys_are_refused():
    assert "keys" in _schema_error(dict[bytes, str])


def test_enum_keys_are_refused():
    assert "keys" in _schema_error(dict[Color, str])


def test_message_keys_are_refused():
    assert "keys" in _schema_error(dict[Item, str])


def test_int_keys_need_key_type():
    assert "key_type" in _schema_error(dict[int, str])


def test_key_type_must_be_an_integer_type():
    assert "not an integer" in _schema_error(dict[int, str], key_type=FLOAT)


def test_key_type_on_a_string_key_is_refused_rather_than_ignored():
    assert "key_type" in _schema_error(dict[str, str], key_type=INT32)


def test_nested_container_values_are_refused():
    _schema_error(dict[str, list[int]])
    _schema_error(dict[str, dict[str, int]])


def test_float_values_still_need_a_precision_hint():
    assert "ambiguous" in _schema_error(dict[str, float])


def test_int_field_with_a_float_hint_is_refused():
    """Found while generalizing: `int` + type=DOUBLE was accepted and then
    encoded nonsense."""
    assert "not an integer" in _schema_error(int, type=DOUBLE)


def test_int_key_out_of_range_is_refused_on_assignment():
    with pytest.raises(ValueError):
        M(i32={2**31: "x"})
    with pytest.raises(ValueError):
        M(u32={-1: "x"})
    M(u64={2**64 - 1: "x"})  # in range: fine


def test_int_value_out_of_range_is_refused_on_assignment():
    with pytest.raises(ValueError):
        M(s2i64={"a": 2**63})
    with pytest.raises(ValueError):
        M(s2i32={"a": 2**31})  # untyped dict[str, int] is still int32


# ---- descriptors ----


def _by_name(items):
    return {i.name: i for i in items}


def _normalized(file):
    """Drop json_name (protoc fills it; it isn't part of the wire layout and
    protoform doesn't emit it) so the two descriptors can be compared."""
    file = descriptor_pb2.FileDescriptorProto.FromString(file.SerializeToString())
    for m in file.message_type:
        for f in m.field:
            f.ClearField("json_name")
        for n in m.nested_type:
            for f in n.field:
                f.ClearField("json_name")
    return file


def _ours():
    fds = descriptor_pb2.FileDescriptorSet.FromString(
        build_file_descriptor_set("mapsgen", [M])
    )
    return _normalized(fds.file[0])


def test_descriptor_matches_the_one_protoc_derives_from_the_proto(oracle):
    ref = _normalized(
        descriptor_pb2.FileDescriptorSet.FromString(
            oracle.REF_PROTOSET.read_bytes()
        ).file[0]
    )
    ours = _ours()
    assert _by_name(ours.message_type).keys() == _by_name(ref.message_type).keys()
    for name, ref_msg in _by_name(ref.message_type).items():
        assert _by_name(ours.message_type)[name] == ref_msg, name
    assert _by_name(ours.enum_type) == _by_name(ref.enum_type)


def test_code_generated_from_our_descriptor_reads_our_bytes_like_the_oracle(
    oracle, tmp_path
):
    from grpc_tools import protoc

    (tmp_path / "mapsgen.protoset").write_bytes(
        build_file_descriptor_set("mapsgen", [M])
    )
    rc = protoc.main(
        [
            "protoc",
            f"--descriptor_set_in={tmp_path / 'mapsgen.protoset'}",
            f"--python_out={tmp_path}",
            "mapsgen.proto",
        ]
    )
    assert rc == 0

    m = M(
        s2s={"a": "b"},
        s2b={"k": b"\x00\xff"},
        s2bool={"t": True},
        s2i64={"n": -9},
        s2s32={"z": -3},
        s2u64={"big": 2**64 - 1},
        s2d={"d": 1.5},
        s2f={"f": 0.25},
        s2e={"c": 2},
        s2m={"i": Item(label="x")},
        i32={-4: "a"},
        i64={2**40: "b"},
        u32={7: "c"},
        u64={2**63: "d"},
        sx32={-8: "e"},
        sx64={-(2**40): "f"},
        b2s={True: "yes", False: "no"},
        blob=b"raw",
        blobs=[b"x", b"", b"y"],
        s2i32={"q": -1},
    )
    wire = m.to_bytes()

    expected = oracle.M()
    expected.ParseFromString(wire)
    expected_json = json_format.MessageToJson(expected, sort_keys=True)

    script = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import mapsgen_pb2; from google.protobuf import json_format;"
        "m = mapsgen_pb2.M(); m.ParseFromString(bytes.fromhex(sys.argv[2]));"
        "sys.stdout.write(json_format.MessageToJson(m, sort_keys=True))"
    )
    r = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path), wire.hex()],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == expected_json
