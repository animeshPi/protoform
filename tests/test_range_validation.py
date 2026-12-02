"""
Closes the "no bounds validation" gap from the earlier audit. Real
protobuf raises ValueError immediately on assignment for an out-of-range
int value -- confirmed directly (TestInt(value=2**31) and
TestWireHints(u32=-1) both raise "Value out of range"). We match that
behavior and timing (at assignment, not deferred to to_bytes()).
"""

import pytest

from protoform.schema import INT32, SINT32, UINT32, Field, Message


class HasInt32(Message):
    value: int = Field(1, type=INT32)


class HasUint32(Message):
    value: int = Field(1, type=UINT32)


class HasRepeated(Message):
    values: list[int] = Field(1, type=INT32)


class HasMap(Message):
    counts: dict[str, int] = Field(1)


def test_int32_rejects_one_past_max():
    with pytest.raises(ValueError, match="out of range"):
        HasInt32(value=2**31)


def test_int32_rejects_one_past_min():
    with pytest.raises(ValueError, match="out of range"):
        HasInt32(value=-(2**31) - 1)


def test_int32_accepts_boundary_values():
    HasInt32(value=2**31 - 1)   # max, should not raise
    HasInt32(value=-(2**31))    # min, should not raise


def test_uint32_rejects_negative():
    with pytest.raises(ValueError, match="out of range"):
        HasUint32(value=-1)


def test_uint32_rejects_one_past_max():
    with pytest.raises(ValueError, match="out of range"):
        HasUint32(value=2**32)


def test_repeated_field_validates_every_element():
    with pytest.raises(ValueError, match="out of range"):
        HasRepeated(values=[1, 2, 2**31])  # the bad one is buried in the list


def test_map_values_validate_against_implicit_int32():
    with pytest.raises(ValueError, match="out of range"):
        HasMap(counts={"a": 1, "b": 2**31})


def test_validation_happens_at_assignment_not_at_encode():
    """Matches real protobuf's timing, confirmed earlier: the error fires
    on construction, not silently deferred until to_bytes() is called."""
    with pytest.raises(ValueError):
        HasInt32(value=2**31)
    # (if this didn't raise above, a .to_bytes() call would be the only
    #  other place it could possibly fire -- it shouldn't get that far)
