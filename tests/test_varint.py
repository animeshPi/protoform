"""
Phase 1 checkpoint: our varint/tag encoder must produce bytes byte-for-byte
identical to what the real, protoc-generated protobuf runtime produces.
"""

import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from protoform.encoding.varint import (
    WIRETYPE_VARINT,
    decode_tag,
    decode_varint,
    encode_tag,
    encode_varint,
    zigzag_decode,
    zigzag_encode,
)

# `scratch/` holds .proto files compiled by real protoc, used only as an
# oracle for tests — never shipped as part of the installed package.
sys.path.insert(0, str(Path(__file__).parent.parent / "scratch"))
import test_pb2  # noqa: E402


# ---- round-trip tests (no oracle needed, just internal consistency) ----


@given(st.integers(min_value=0, max_value=2**64 - 1))
def test_varint_roundtrip_unsigned(n):
    encoded = encode_varint(n)
    decoded, offset = decode_varint(encoded)
    assert decoded == n
    assert offset == len(encoded)


@given(st.integers(min_value=-(2**63), max_value=2**63 - 1))
def test_zigzag_roundtrip(n):
    assert zigzag_decode(zigzag_encode(n)) == n


@given(st.integers(min_value=0, max_value=15), st.integers(min_value=0, max_value=5))
def test_tag_roundtrip(field_number, wire_type):
    encoded = encode_tag(field_number, wire_type)
    fn, wt, offset = decode_tag(encoded)
    assert (fn, wt) == (field_number, wire_type)
    assert offset == len(encoded)


# ---- oracle tests: must match the real protobuf runtime exactly ----


@given(st.integers(min_value=-(2**31), max_value=2**31 - 1))
def test_int32_field_matches_protobuf_oracle(value):
    """
    A single int32 field, field number 1, encoded by hand vs. encoded by
    the real google.protobuf runtime (via protoc-generated test_pb2).
    Proto3 omits default values, so 0 encodes to nothing on both sides.
    """
    oracle = test_pb2.TestInt(value=value).SerializeToString()

    if value == 0:
        ours = b""
    else:
        ours = encode_tag(1, WIRETYPE_VARINT) + encode_varint(value)

    assert ours == oracle, (
        f"mismatch for value={value}: ours={ours.hex()} oracle={oracle.hex()}"
    )


def test_known_values_regression():
    """Pinned examples from manual inspection, kept as a fast regression check."""
    cases = {
        1: "0801",
        127: "087f",
        128: "088001",
        300: "08ac02",
        16384: "08808001",
        -1: "08ffffffffffffffffff01",
    }
    for value, expected_hex in cases.items():
        ours = encode_tag(1, WIRETYPE_VARINT) + encode_varint(value)
        assert ours.hex() == expected_hex, f"value={value}"
