"""
Back-check pass: closes gaps where something was built and reasoned about
but never actually proven against the oracle at the layer that matters.
"""

import sys
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from protoform.schema import (
    DOUBLE, FLOAT, INT64, SINT32, SINT64, UINT32, UINT64,
    Field, Message,
)

sys.path.insert(0, str(Path(__file__).parent.parent / "scratch"))
import test_pb2  # noqa: E402


class WireHints(Message):
    s32: int = Field(1, type=SINT32)
    s64: int = Field(2, type=SINT64)
    u32: int = Field(3, type=UINT32)
    u64: int = Field(4, type=UINT64)
    i64: int = Field(5, type=INT64)
    f: float = Field(6, type=FLOAT)
    flags: list[bool] = Field(7)
    scores: list[float] = Field(8, type=FLOAT)
    weights: list[float] = Field(9, type=DOUBLE)


# ---- every previously-unverified wire hint, byte-compared against the oracle ----


@given(st.integers(min_value=-(2**31), max_value=2**31 - 1))
def test_sint32_matches_oracle(v):
    oracle = test_pb2.TestWireHints(s32=v).SerializeToString()
    assert WireHints(s32=v).to_bytes() == oracle
    assert WireHints.from_bytes(oracle).s32 == v


@given(st.integers(min_value=-(2**63), max_value=2**63 - 1))
def test_sint64_matches_oracle(v):
    oracle = test_pb2.TestWireHints(s64=v).SerializeToString()
    assert WireHints(s64=v).to_bytes() == oracle
    assert WireHints.from_bytes(oracle).s64 == v


@given(st.integers(min_value=0, max_value=2**32 - 1))
def test_uint32_matches_oracle(v):
    oracle = test_pb2.TestWireHints(u32=v).SerializeToString()
    assert WireHints(u32=v).to_bytes() == oracle
    assert WireHints.from_bytes(oracle).u32 == v


@given(st.integers(min_value=0, max_value=2**64 - 1))
def test_uint64_matches_oracle(v):
    oracle = test_pb2.TestWireHints(u64=v).SerializeToString()
    assert WireHints(u64=v).to_bytes() == oracle
    assert WireHints.from_bytes(oracle).u64 == v


@given(st.integers(min_value=-(2**63), max_value=2**63 - 1))
def test_int64_matches_oracle(v):
    oracle = test_pb2.TestWireHints(i64=v).SerializeToString()
    assert WireHints(i64=v).to_bytes() == oracle
    assert WireHints.from_bytes(oracle).i64 == v


@given(st.floats(width=32, allow_nan=False, allow_infinity=False, allow_subnormal=False))
def test_float_matches_oracle(v):
    oracle = test_pb2.TestWireHints(f=v).SerializeToString()
    assert WireHints(f=v).to_bytes() == oracle


# ---- packed repeated bool / float / double: built, never oracle-tested ----


@given(st.lists(st.booleans()))
def test_packed_repeated_bool_matches_oracle(flags):
    oracle = test_pb2.TestWireHints(flags=flags).SerializeToString()
    assert WireHints(flags=flags).to_bytes() == oracle
    assert WireHints.from_bytes(oracle).flags == flags


@given(st.lists(st.floats(width=32, allow_nan=False, allow_infinity=False, allow_subnormal=False)))
@settings(max_examples=30)
def test_packed_repeated_float_matches_oracle(scores):
    oracle = test_pb2.TestWireHints(scores=scores).SerializeToString()
    assert WireHints(scores=scores).to_bytes() == oracle


@given(st.lists(st.floats(allow_nan=False, allow_infinity=False, allow_subnormal=False)))
@settings(max_examples=30)
def test_packed_repeated_double_matches_oracle(weights):
    oracle = test_pb2.TestWireHints(weights=weights).SerializeToString()
    assert WireHints(weights=weights).to_bytes() == oracle


def test_known_sint32_regression():
    """Sanity pin: sint32 should be CHEAP for negatives, unlike plain int32.
    int32(-1) is 10 bytes (phase 1); sint32(-1) should be 2 bytes via zigzag."""
    assert len(WireHints(s32=-1).to_bytes()) == 2
