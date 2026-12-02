"""
Phase 3 checkpoint: packed repeated scalars, unpacked repeated strings,
and a scoped string->int32 map, all matched against the real protobuf
runtime — including the empty-collection omission rule and the map
ordering caveat (see the multi-entry map test below).
"""

import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from protoform.encoding.repeated import (
    encode_packed_varint_field,
    encode_repeated_string_field,
    encode_string_to_int32_map_field,
)

sys.path.insert(0, str(Path(__file__).parent.parent / "scratch"))
import test_pb2  # noqa: E402


@given(st.lists(st.integers(min_value=0, max_value=2**31 - 1)))
def test_packed_int32_matches_oracle(numbers):
    oracle = test_pb2.TestRepeated(numbers=numbers).SerializeToString()
    assert encode_packed_varint_field(1, numbers) == oracle


@given(st.lists(st.text()))
def test_repeated_string_matches_oracle(names):
    oracle = test_pb2.TestRepeated(names=names).SerializeToString()
    assert encode_repeated_string_field(2, names) == oracle


@given(
    st.dictionaries(
        st.text(min_size=1, max_size=10),
        st.integers(min_value=0, max_value=2**31 - 1),
        max_size=1,
    )
)
def test_single_entry_map_matches_oracle_bytes(mapping):
    """With at most one entry there's only one possible wire order, so
    exact byte equality is meaningful here."""
    oracle = test_pb2.TestMap(counts=mapping).SerializeToString()
    assert encode_string_to_int32_map_field(1, mapping) == oracle


@given(
    st.dictionaries(
        st.text(min_size=1, max_size=10),
        st.integers(min_value=0, max_value=2**31 - 1),
        max_size=5,
    )
)
def test_multi_entry_map_roundtrips_through_real_parser(mapping):
    """
    protobuf's own map serialization order is unspecified (it follows the
    C++ map's internal hash order, not insertion order) — confirmed
    directly: a 2+ entry map encoded here produced different bytes than
    the oracle even though both decode to the same dict. So for maps with
    more than one entry, the correctness bar isn't "identical bytes,"
    it's "the real protobuf parser reconstructs an equal dict from what
    we wrote." That's what actually matters for wire compatibility.
    """
    ours = encode_string_to_int32_map_field(1, mapping)
    parsed_back = test_pb2.TestMap.FromString(ours)
    assert dict(parsed_back.counts) == mapping


def test_empty_collections_are_omitted():
    assert encode_packed_varint_field(1, []) == b""
    assert encode_repeated_string_field(2, []) == b""
    assert encode_string_to_int32_map_field(1, {}) == b""


def test_zero_elements_inside_nonempty_list_are_kept():
    """A non-empty list still encodes every element, zeros included —
    the omission rule is about the whole field, not individual elements."""
    oracle = test_pb2.TestRepeated(numbers=[0, 1]).SerializeToString()
    assert encode_packed_varint_field(1, [0, 1]) == oracle


def test_known_values_from_manual_inspection():
    """Pinned against the exact bytes produced during manual exploration."""
    assert encode_packed_varint_field(1, [1, 2, 300]).hex() == "0a040102ac02"
    assert encode_repeated_string_field(2, ["ab", "c"]).hex() == "12026162120163"
