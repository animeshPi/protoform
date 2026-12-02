"""
Explicit wire-type markers for Python types that protobuf distinguishes
but Python doesn't: `int` could be int32/int64/uint32/uint64/sint32/sint64,
`float` could be float/double. str/bytes/bool are unambiguous and never
need one of these.
"""

import enum


class WireHint(enum.Enum):
    INT32 = "int32"
    INT64 = "int64"
    UINT32 = "uint32"
    UINT64 = "uint64"
    SINT32 = "sint32"
    SINT64 = "sint64"
    FLOAT = "float"
    DOUBLE = "double"


INT32 = WireHint.INT32
INT64 = WireHint.INT64
UINT32 = WireHint.UINT32
UINT64 = WireHint.UINT64
SINT32 = WireHint.SINT32
SINT64 = WireHint.SINT64
FLOAT = WireHint.FLOAT
DOUBLE = WireHint.DOUBLE

_PLAIN_INT_HINTS = {WireHint.INT32, WireHint.INT64, WireHint.UINT32, WireHint.UINT64}
_ZIGZAG_INT_HINTS = {WireHint.SINT32, WireHint.SINT64}
_INT_HINTS = _PLAIN_INT_HINTS | _ZIGZAG_INT_HINTS
_FLOAT_HINTS = {WireHint.FLOAT, WireHint.DOUBLE}

# Value ranges per wire hint, used to validate on assignment. Confirmed
# against the real protobuf runtime: TestInt(value=2**31) and
# TestWireHints(u32=-1) both raise ValueError("Value out of range: ...")
# rather than silently wrapping/truncating -- we match that behavior.
# sint32/sint64 share int32/int64's represented value range; zigzag only
# changes the wire encoding, not which Python values are valid.
_INT_RANGES: dict[WireHint, tuple[int, int]] = {
    WireHint.INT32: (-(2**31), 2**31 - 1),
    WireHint.SINT32: (-(2**31), 2**31 - 1),
    WireHint.UINT32: (0, 2**32 - 1),
    WireHint.INT64: (-(2**63), 2**63 - 1),
    WireHint.SINT64: (-(2**63), 2**63 - 1),
    WireHint.UINT64: (0, 2**64 - 1),
}


def check_int_range(value: int, wire_hint: "WireHint", field_name: str) -> None:
    lo, hi = _INT_RANGES[wire_hint]
    if not (lo <= value <= hi):
        raise ValueError(
            f"field {field_name!r}: value {value} out of range for {wire_hint.value} "
            f"(valid range is {lo}..{hi})"
        )
