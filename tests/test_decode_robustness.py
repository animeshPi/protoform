"""
Back-check pass, round 2: real bugs found by actively trying to break the
decoder (not just re-reading it), rather than ones merely reasoned about.
All three are permanent regressions now that they're fixed.
"""

import struct
from enum import IntEnum

from protoform.encoding.varint import encode_tag, encode_varint
from protoform.schema import FLOAT, INT32, Field, Message


class Status(IntEnum):
    UNKNOWN = 0
    ACTIVE = 1
    DISABLED = 2


class HasStatus(Message):
    status: Status = Field(1)


class Nums(Message):
    values: list[int] = Field(1, type=INT32)


class Scores(Message):
    values: list[float] = Field(1, type=FLOAT)


def test_unknown_enum_value_does_not_crash_the_decoder():
    """Real bug, confirmed before fixing: a sender on a schema with an
    enum value our schema doesn't know about used to raise ValueError
    and abort the whole decode. Real protobuf tolerates this -- a reader
    on an older schema shouldn't break just because a newer value showed
    up. We now fall back to the raw int rather than crashing."""
    from protoform.encoding.nested import encode_enum_field

    restored = HasStatus.from_bytes(encode_enum_field(1, 5))
    assert restored.status == 5


def test_legacy_unpacked_repeated_int_is_accepted():
    """Real bug, confirmed before fixing: the decoder assumed every
    repeated scalar field arrives packed (wire type LEN) and crashed
    ("truncated length-delimited field") on the legacy/unpacked encoding
    -- three separate VARINT-tagged occurrences of the same field number
    -- which the protobuf spec requires decoders to accept even though
    proto3 encoders always emit packed."""
    unpacked = (
        encode_tag(1, 0) + encode_varint(10)
        + encode_tag(1, 0) + encode_varint(20)
        + encode_tag(1, 0) + encode_varint(30)
    )
    assert Nums.from_bytes(unpacked).values == [10, 20, 30]


def test_legacy_unpacked_repeated_float_is_accepted():
    """Same bug class as above, fixed-width version: unpacked repeated
    float/double uses wire type I32/I64 per element instead of one
    packed LEN blob. Confirmed this also crashed before the fix
    ('truncated varint', from misreading float bytes as a length)."""
    unpacked = (
        encode_tag(1, 5) + struct.pack("<f", 1.5)
        + encode_tag(1, 5) + struct.pack("<f", 2.5)
    )
    assert Scores.from_bytes(unpacked).values == [1.5, 2.5]


def test_mixed_packed_and_unpacked_occurrences_both_accumulate():
    """A decoder has to tolerate either form appearing per-occurrence --
    nothing in the spec says a single message can't mix them (e.g. two
    different senders' output concatenated, or a hand-rolled encoder like
    ours choosing packed while something else on the wire chose unpacked
    for the same logical field across retries/merges)."""
    from protoform.encoding.repeated import encode_packed_varint_field

    mixed = (
        encode_tag(1, 0) + encode_varint(1)
        + encode_packed_varint_field(1, [2, 3])
    )
    assert Nums.from_bytes(mixed).values == [1, 2, 3]
