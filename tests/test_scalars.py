"""
Phase 2 checkpoint: string/bytes/bool/float/double fields must match the
real protobuf runtime byte-for-byte, including proto3's "omit the default
value" rule for each type.
"""

import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from protoform.encoding.scalars import (
    encode_bool_field,
    encode_bytes_field,
    encode_double_field,
    encode_float_field,
    encode_string_field,
)

sys.path.insert(0, str(Path(__file__).parent.parent / "scratch"))
import test_pb2  # noqa: E402


@given(st.text())
def test_string_field_matches_oracle(s):
    oracle = test_pb2.TestScalars(name=s).SerializeToString()
    assert encode_string_field(1, s) == oracle


@given(st.binary())
def test_bytes_field_matches_oracle(b):
    oracle = test_pb2.TestScalars(data=b).SerializeToString()
    assert encode_bytes_field(2, b) == oracle


@given(st.booleans())
def test_bool_field_matches_oracle(flag):
    oracle = test_pb2.TestScalars(flag=flag).SerializeToString()
    assert encode_bool_field(3, flag) == oracle


@given(
    st.floats(
        width=32, allow_nan=False, allow_infinity=False, allow_subnormal=False
    )
)
def test_float_field_matches_oracle(f):
    oracle = test_pb2.TestScalars(f=f).SerializeToString()
    assert encode_float_field(4, f) == oracle


@given(st.floats(allow_nan=False, allow_infinity=False, allow_subnormal=False))
def test_double_field_matches_oracle(d):
    oracle = test_pb2.TestScalars(d=d).SerializeToString()
    assert encode_double_field(5, d) == oracle


def test_combined_message_known_value():
    """Regression check against the byte string we inspected by hand."""
    oracle = test_pb2.TestScalars(
        name="hi", data=b"\x01\x02", flag=True, f=1.5, d=2.5
    ).SerializeToString()

    ours = (
        encode_string_field(1, "hi")
        + encode_bytes_field(2, b"\x01\x02")
        + encode_bool_field(3, True)
        + encode_float_field(4, 1.5)
        + encode_double_field(5, 2.5)
    )
    assert ours == oracle
