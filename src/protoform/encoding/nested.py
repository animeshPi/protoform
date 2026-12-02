"""
Enum and nested/repeated-message field encoding.

Two things that don't generalize from the earlier phases:

- Enums are just varints of the underlying int value — same encoding as
  int32, same "0 is the default, omit it" rule (proto3 requires every
  enum's first value to be 0 for exactly this reason).

- A singular MESSAGE field has real presence, unlike scalars. There is
  no "default value" for a message that proto3 can infer from content —
  an explicitly-set-but-empty submessage (`Address()`) still serializes
  (tag + zero-length payload), confirmed against the oracle: `1200`, not
  nothing. So encode_message_field takes an explicit `payload: bytes |
  None` rather than inferring presence from the payload's content —
  `None` means "field not set," `b""` means "set to an empty message."

- Repeated message fields are never packed (same rule as repeated
  strings/bytes from phase 3) — each element gets its own full
  tag + length + payload, using the *repeated field's* number in every
  element's outer tag; the inner message's own field numbers are a
  completely separate namespace, handled recursively when that
  submessage's bytes were produced.
"""

from __future__ import annotations

from .varint import WIRETYPE_LEN, WIRETYPE_VARINT, encode_tag, encode_varint


def encode_enum_field(field_number: int, value: int) -> bytes:
    """Same wire behavior as a plain int32 field: omit the zero default."""
    if value == 0:
        return b""
    return encode_tag(field_number, WIRETYPE_VARINT) + encode_varint(value)


def encode_message_field(field_number: int, payload: bytes | None) -> bytes:
    """
    `payload` is the submessage's own already-encoded bytes (produced by
    recursively encoding its fields) — this function only adds the outer
    tag + length framing.

    `payload=None` means the field was never set -> omit entirely.
    `payload=b""` means the field was explicitly set to an empty message
    -> still encode (tag + length=0), per the oracle.
    """
    if payload is None:
        return b""
    return encode_tag(field_number, WIRETYPE_LEN) + encode_varint(len(payload)) + payload


def encode_repeated_message_field(field_number: int, payloads: list[bytes]) -> bytes:
    """
    Each element is its own tag + length + payload, concatenated — never
    packed, since message is a LEN type. An empty list is omitted
    entirely (same rule as repeated string/bytes in phase 3).
    """
    if not payloads:
        return b""
    out = bytearray()
    for payload in payloads:
        out += encode_tag(field_number, WIRETYPE_LEN)
        out += encode_varint(len(payload))
        out += payload
    return bytes(out)
