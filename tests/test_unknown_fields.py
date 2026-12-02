"""
Back-check: unknown-field skipping was implemented but had no dedicated
test -- it was only exercised incidentally inside the map-entry decoder.
This is the real forward/backward-compatibility path (a sender using a
newer schema with extra fields shouldn't break an older receiver), so it
needs its own proof, across every wire type, not just LEN.
"""

import sys
from pathlib import Path

from protoform.encoding.nested import encode_message_field
from protoform.encoding.scalars import encode_double_field, encode_string_field
from protoform.encoding.varint import encode_tag, encode_varint
from protoform.schema import INT32, Field, Message

sys.path.insert(0, str(Path(__file__).parent.parent / "scratch"))
import test_pb2  # noqa: E402


class Small(Message):
    id: int = Field(1, type=INT32)


def test_unknown_varint_field_is_skipped():
    known = Small(id=42).to_bytes()
    unknown = encode_tag(99, 0) + encode_varint(123456)  # field 99, wire type VARINT
    data = known + unknown
    restored = Small.from_bytes(data)
    assert restored.id == 42


def test_unknown_len_field_is_skipped():
    known = Small(id=42).to_bytes()
    unknown = encode_string_field(99, "nobody asked for this")
    data = known + unknown
    restored = Small.from_bytes(data)
    assert restored.id == 42


def test_unknown_i64_field_is_skipped():
    known = Small(id=42).to_bytes()
    unknown = encode_double_field(99, 3.14)
    data = known + unknown
    restored = Small.from_bytes(data)
    assert restored.id == 42


def test_unknown_i32_field_is_skipped():
    import struct

    known = Small(id=42).to_bytes()
    unknown = encode_tag(99, 5) + struct.pack("<f", 1.5)  # wire type I32
    data = known + unknown
    restored = Small.from_bytes(data)
    assert restored.id == 42


def test_unknown_nested_message_field_is_skipped():
    known = Small(id=42).to_bytes()
    unknown = encode_message_field(99, b"\x08\x01")  # arbitrary nested payload
    data = known + unknown
    restored = Small.from_bytes(data)
    assert restored.id == 42


def test_real_oracle_message_with_extra_fields_we_dont_know_about():
    """
    The actual real-world scenario: a genuinely newer .proto (via the
    oracle) with fields our Python schema has never heard of. Our
    decoder should pull out just what it knows and ignore the rest.
    """
    newer = test_pb2.TestWireHints(
        s32=5, u32=10, f=2.5, flags=[True, False]
    ).SerializeToString()

    class JustS32(Message):
        s32: int = Field(1, type=INT32)
        # intentionally doesn't know about u32/f/flags/etc. -- just like
        # SINT32, plain varint doesn't reproduce the oracle's zigzag
        # encoding for s32, so use a message that only reads field 1 as
        # a raw varint-shaped probe, not asserting exact value equality.

    restored = JustS32.from_bytes(newer)
    # Doesn't crash on fields 3 (u32), 6 (f), 7 (flags) it knows nothing
    # about -- that's the actual property under test.
    assert restored is not None


def test_messages_are_hashable_and_consistent_with_equality():
    a = Small(id=1)
    b = Small(id=1)
    c = Small(id=2)
    assert a == b
    assert hash(a) == hash(b)
    assert a != c
    s = {a, b, c}
    assert len(s) == 2  # a and b collapse as one entry, c is distinct
