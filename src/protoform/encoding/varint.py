"""
Varint and tag encoding — the foundation of the protobuf wire format.

Wire types (the low 3 bits of every tag byte):
    0 = VARINT        (int32, int64, uint32, uint64, sint32, sint64, bool, enum)
    1 = I64            (fixed64, sfixed64, double)
    2 = LEN            (string, bytes, embedded messages, packed repeated fields)
    5 = I32            (fixed32, sfixed32, float)

A tag is encoded as a single varint: (field_number << 3) | wire_type.
"""

from __future__ import annotations

WIRETYPE_VARINT = 0
WIRETYPE_I64 = 1
WIRETYPE_LEN = 2
WIRETYPE_I32 = 5


def encode_varint(value: int) -> bytes:
    """
    Encode a non-negative integer as a protobuf varint (LEB128-style).

    Every byte uses its top bit as a "more bytes follow" continuation flag;
    the low 7 bits carry the payload, least-significant group first.

    NOTE: protobuf varints for int32/int64 are NOT zigzag-encoded — negative
    values are sign-extended to 64 bits first, which is why -1 takes 10 bytes.
    Zigzag (for sint32/sint64) is a separate transform applied *before* this
    function, not part of this function itself.
    """
    if value < 0:
        # Sign-extend to 64 bits, matching protobuf's behavior for
        # plain int32/int64 fields (not sint32/sint64).
        value &= (1 << 64) - 1

    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)  # continuation bit set
        else:
            out.append(byte)
            break
    return bytes(out)


def decode_varint(data: bytes, offset: int = 0) -> tuple[int, int]:
    """
    Decode a varint starting at `offset`.

    Returns (value, new_offset) where new_offset points just past the
    varint, so callers can keep decoding the rest of the message.
    """
    result = 0
    shift = 0
    pos = offset
    while True:
        if pos >= len(data):
            raise ValueError("truncated varint")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            break
        shift += 7
        if shift >= 70:
            raise ValueError("varint too long")
    return result, pos


def zigzag_encode(value: int) -> int:
    """
    Map signed ints to unsigned so small negatives stay small (sint32/64).
    0,-1,1,-2,2,... -> 0,1,2,3,4,...
    """
    return (value << 1) ^ (value >> 63)


def zigzag_decode(value: int) -> int:
    """Inverse of zigzag_encode."""
    return (value >> 1) ^ -(value & 1)


def encode_tag(field_number: int, wire_type: int) -> bytes:
    """Encode a field tag: (field_number << 3) | wire_type, as a varint."""
    return encode_varint((field_number << 3) | wire_type)


def decode_tag(data: bytes, offset: int = 0) -> tuple[int, int, int]:
    """Decode a tag. Returns (field_number, wire_type, new_offset)."""
    tag, new_offset = decode_varint(data, offset)
    return tag >> 3, tag & 0x7, new_offset
