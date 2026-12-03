import pytest

from neermithran.protocol import (
    FAULT_DHT,
    FAULT_TANK_DRY,
    Frame,
    ProtocolError,
    SeqCounter,
    checksum,
    decode,
    describe_faults,
    encode,
)


def test_round_trip():
    frame = Frame("TEL", "N01", 42, {"SR": "612", "T": "31.4", "P": "0"})
    assert decode(encode(frame)) == frame


def test_encode_format():
    line = encode(Frame("PING", "N01", 7))
    assert line == f"$PING,N01,7*{checksum('PING,N01,7')}\n"


def test_decode_ignores_leading_noise():
    line = "garbage" + encode(Frame("ACK", "N01", 3, {"REF": "9", "OK": "1"}))
    assert decode(line).fields == {"REF": "9", "OK": "1"}


def test_bad_checksum_rejected():
    line = encode(Frame("TEL", "N01", 1, {"SR": "500"})).replace("500", "501")
    with pytest.raises(ProtocolError, match="checksum"):
        decode(line)


@pytest.mark.parametrize("line", ["", "# debug", "$TEL,N01", "$TEL,N01,1*ZZZ", "$*00"])
def test_malformed_lines_rejected(line):
    with pytest.raises(ProtocolError):
        decode(line)


def test_invalid_values_rejected():
    with pytest.raises(ProtocolError):
        encode(Frame("TEL", "N01", 1, {"X": "a,b"}))
    with pytest.raises(ProtocolError):
        encode(Frame("TEL", "bad id!", 1))


def test_frame_too_long_rejected():
    with pytest.raises(ProtocolError, match="too long"):
        encode(Frame("TEL", "N01", 1, {f"K{i}": "1234567890" for i in range(10)}))


def test_na_values_are_none():
    frame = Frame("TEL", "N01", 1, {"T": "NA", "SR": "512"})
    assert frame.get_float("T") is None
    assert frame.get_int("SR") == 512
    assert frame.get_float("missing") is None


def test_seq_counter_wraps():
    counter = SeqCounter(0xFFFF)
    assert counter.next() == 0xFFFF
    assert counter.next() == 0


def test_describe_faults():
    assert describe_faults(FAULT_DHT | FAULT_TANK_DRY) == [
        "DHT11 read failed",
        "Pump stopped: tank dry",
    ]
