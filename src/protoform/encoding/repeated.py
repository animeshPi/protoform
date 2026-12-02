"""
Repeated and map field encoding.

Key rules, confirmed against the real protobuf runtime:

- repeated VARINT-family scalars (int32, int64, uint32, bool, enum, etc.)
  are PACKED by default in proto3: one tag, one length (of the whole
  blob), then every element's varint back to back with no per-element
  framing.

- repeated LENGTH-DELIMITED types (string, bytes, message) are NEVER
  packed: each element gets its own full tag + length + payload.

- an empty repeated field (or empty map) is omitted entirely, same
  "default means absent" rule as every scalar field. A *non-empty* list
  still encodes every element, including default-valued ones — the
  omission rule is about the whole field being empty, not about
  individual elements inside it.

- map<K, V> is exactly sugar for `repeated message { K key = 1; V value = 2; }`.
  Each entry is its own LEN-framed sub-message (never packed, since it's
  a message type), containing a normal field-1/field-2 encoding inside.
"""

from __future__ import annotations

from .varint import WIRETYPE_LEN, WIRETYPE_VARINT, encode_tag, encode_varint


def _encode_string_field_raw(field_number: int, value: str) -> bytes:
    """
    Unconditional string field encoding — no default-omission check.
    Used for elements *inside* a repeated field or a map entry, where
    being in the collection at all is what's meaningful, not whether the
    value equals the type's default. Distinct from encode_string_field
    in scalars.py, which is only correct for singular top-level fields.
    """
    payload = value.encode("utf-8")
    return encode_tag(field_number, WIRETYPE_LEN) + encode_varint(len(payload)) + payload


def _encode_int32_field_raw(field_number: int, value: int) -> bytes:
    """Unconditional int32 field encoding — see _encode_string_field_raw."""
    return encode_tag(field_number, WIRETYPE_VARINT) + encode_varint(value)


def encode_packed_varint_field(field_number: int, values: list[int]) -> bytes:
    """
    Packed repeated varint-family field (e.g. `repeated int32`).
    Caller is responsible for zigzag-encoding first if the field type is
    sint32/sint64 — this just concatenates whatever varints it's given.
    """
    if not values:
        return b""
    payload = b"".join(encode_varint(v) for v in values)
    return encode_tag(field_number, WIRETYPE_LEN) + encode_varint(len(payload)) + payload


def decode_packed_varints(payload: bytes) -> list[int]:
    """Decode a packed varint field's payload (tag/length already stripped)."""
    from .varint import decode_varint

    values = []
    offset = 0
    while offset < len(payload):
        value, offset = decode_varint(payload, offset)
        values.append(value)
    return values


def encode_repeated_string_field(field_number: int, values: list[str]) -> bytes:
    """
    Repeated string field. NOT packed — length-delimited types never are.
    Every element is written, including empty strings inside a non-empty
    list — only a wholly empty list is omitted.
    """
    if not values:
        return b""
    return b"".join(_encode_string_field_raw(field_number, v) for v in values)


def encode_string_to_int32_map_field(field_number: int, mapping: dict[str, int]) -> bytes:
    """
    A scoped, hardcoded stand-in for `map<string, int32>` — the general
    "any key type, any value type" version waits until the schema/Message
    layer exists (phase 5+), since it needs real type information to pick
    the right per-field encoder.

    Each entry is its own LEN-framed sub-message: key is always field 1
    (string), value is always field 2 (varint int32), per the protobuf
    map-as-repeated-message convention. Both are force-encoded even at
    their zero value — map entries don't apply default-omission to their
    own key/value fields.
    """
    if not mapping:
        return b""

    out = bytearray()
    for key, value in mapping.items():
        entry = _encode_string_field_raw(1, key) + _encode_int32_field_raw(2, value)
        out += encode_tag(field_number, WIRETYPE_LEN)
        out += encode_varint(len(entry))
        out += entry
    return bytes(out)
