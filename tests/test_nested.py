"""
Phase 4 checkpoint: enums, singular nested messages (including the
explicit-empty-vs-unset presence distinction), and repeated messages,
all matched against the real protobuf runtime.
"""

import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from protoform.encoding.nested import (
    encode_enum_field,
    encode_message_field,
    encode_repeated_message_field,
)
from protoform.encoding.scalars import encode_string_field

sys.path.insert(0, str(Path(__file__).parent.parent / "scratch"))
import test_pb2  # noqa: E402


def _address_payload(city: str = "", zip_: str = "") -> bytes:
    """Build an Address submessage's bytes by hand, reusing the ordinary
    singular-string-field encoder — Address's own fields behave exactly
    like any other singular scalar field (omit-on-default applies)."""
    return encode_string_field(1, city) + encode_string_field(2, zip_)


# ---- enums ----


@given(st.sampled_from([0, 1, 2]))
def test_enum_field_matches_oracle(status):
    oracle = test_pb2.TestNested(status=status).SerializeToString()
    assert encode_enum_field(1, status) == oracle


# ---- singular nested message, including the presence distinction ----


def test_nested_message_matches_oracle():
    oracle = test_pb2.TestNested(
        address=test_pb2.Address(city="Delhi", zip="110001")
    ).SerializeToString()
    ours = encode_message_field(2, _address_payload("Delhi", "110001"))
    assert ours == oracle


def test_explicitly_set_empty_message_is_still_present():
    """The key presence-vs-scalar distinction: Address() explicitly set
    still serializes as tag + zero-length payload, unlike an omitted
    scalar default."""
    oracle = test_pb2.TestNested(address=test_pb2.Address()).SerializeToString()
    ours = encode_message_field(2, _address_payload())  # payload == b""
    assert ours == oracle == bytes.fromhex("1200")


def test_unset_message_field_is_omitted():
    oracle = test_pb2.TestNested().SerializeToString()
    ours = encode_message_field(2, None)
    assert ours == oracle == b""


# ---- repeated message ----


@given(st.lists(st.text(max_size=10), max_size=5))
def test_repeated_message_matches_oracle(cities):
    oracle = test_pb2.TestNested(
        addresses=[test_pb2.Address(city=c) for c in cities]
    ).SerializeToString()
    ours = encode_repeated_message_field(
        3, [_address_payload(city=c) for c in cities]
    )
    assert ours == oracle


def test_known_values_from_manual_inspection():
    assert encode_enum_field(1, 1).hex() == "0801"
    assert encode_enum_field(1, 0) == b""
    assert encode_enum_field(1, 2).hex() == "0802"
    assert (
        encode_repeated_message_field(
            3, [_address_payload(city="A"), _address_payload(city="B")]
        ).hex()
        == "1a030a01411a030a0142"
    )
