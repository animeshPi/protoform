"""
Scalar field encoding, built on top of varint.py.

New concept vs. phase 1: WIRETYPE_LEN fields carry their own length prefix
(a varint) before the payload — this is exactly the mechanism nested
messages will reuse later, so getting it right here matters twice over.

Fixed-width types (float/double) use IEEE-754, little-endian, no varint
involved at all — that's what WIRETYPE_I32 / WIRETYPE_I64 mean.
"""

from __future__ import annotations

import struct

from .varint import (
    WIRETYPE_I32,
    WIRETYPE_I64,
    WIRETYPE_LEN,
    WIRETYPE_VARINT,
    decode_varint,
    encode_tag,
    encode_varint,
)


# ---- length-delimited: string / bytes ----


def encode_string_field(field_number: int, value: str) -> bytes:
    """proto3 omits the field entirely when value == '' (the type's default)."""
    if value == "":
        return b""
    payload = value.encode("utf-8")
    return encode_tag(field_number, WIRETYPE_LEN) + encode_varint(len(payload)) + payload


def encode_bytes_field(field_number: int, value: bytes) -> bytes:
    """proto3 omits the field entirely when value == b'' (the type's default)."""
    if value == b"":
        return b""
    return encode_tag(field_number, WIRETYPE_LEN) + encode_varint(len(value)) + value


def decode_length_delimited(data: bytes, offset: int) -> tuple[bytes, int]:
    """Decode a LEN payload's raw bytes (caller already consumed the tag)."""
    length, offset = decode_varint(data, offset)
    end = offset + length
    if end > len(data):
        raise ValueError("truncated length-delimited field")
    return data[offset:end], end


# ---- varint: bool ----


def encode_bool_field(field_number: int, value: bool) -> bytes:
    """Bools are just a varint 0 or 1; proto3 omits False (the default)."""
    if not value:
        return b""
    return encode_tag(field_number, WIRETYPE_VARINT) + encode_varint(1)


# ---- fixed-width: float / double ----


def encode_float_field(field_number: int, value: float) -> bytes:
    """
    32-bit IEEE-754, little-endian. proto3 omits the default — but the
    default is +0.0 specifically, checked by bit pattern, not by `== 0.0`.
    Python's `-0.0 == 0.0` is True, yet protobuf still encodes -0.0 as a
    real, present value (its sign bit is set). Pack first, then check
    whether the resulting bytes are the all-zero pattern.
    """
    packed = struct.pack("<f", value)
    if packed == b"\x00\x00\x00\x00":
        return b""
    return encode_tag(field_number, WIRETYPE_I32) + packed


def encode_double_field(field_number: int, value: float) -> bytes:
    """64-bit IEEE-754, little-endian. Same -0.0 caveat as encode_float_field."""
    packed = struct.pack("<d", value)
    if packed == b"\x00" * 8:
        return b""
    return encode_tag(field_number, WIRETYPE_I64) + packed


def decode_float(data: bytes, offset: int) -> tuple[float, int]:
    (value,) = struct.unpack_from("<f", data, offset)
    return value, offset + 4


def decode_double(data: bytes, offset: int) -> tuple[float, int]:
    (value,) = struct.unpack_from("<d", data, offset)
    return value, offset + 8
