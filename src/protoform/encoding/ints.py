"""
Generic integer-family field encoding: int32, int64, uint32, uint64,
sint32, sint64 — all six share the VARINT wire type, differing only in
whether they're zigzag-encoded (the sint variants) and whether negative
values are meaningful at all (uint variants never are, by convention).
"""

from __future__ import annotations

from .varint import (
    WIRETYPE_VARINT,
    decode_varint,
    encode_tag,
    encode_varint,
    zigzag_decode,
    zigzag_encode,
)

_ZIGZAG_KINDS = {"sint32", "sint64"}


def encode_int_field(field_number: int, value: int, kind: str) -> bytes:
    """`kind` is one of int32/int64/uint32/uint64/sint32/sint64."""
    if value == 0:
        return b""
    raw = zigzag_encode(value) if kind in _ZIGZAG_KINDS else value
    return encode_tag(field_number, WIRETYPE_VARINT) + encode_varint(raw)


def decode_int_value(raw: int, kind: str) -> int:
    """
    `raw` is the already-varint-decoded unsigned integer. For sint kinds,
    undo zigzag. For plain signed kinds (int32/int64), undo the 64-bit
    sign-extension that encode_varint applied to negative values — if the
    top bit is set, it was a negative number.
    """
    if kind in _ZIGZAG_KINDS:
        return zigzag_decode(raw)
    if kind in ("int32", "int64") and raw >= (1 << 63):
        return raw - (1 << 64)
    return raw
