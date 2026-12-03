"""NeerMithran Link Protocol (NMP) v1 — framing, parsing and checksums.

See docs/protocol.md for the specification.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_FRAME_LEN = 120
BROADCAST = "*"

NODE_ID_RE = re.compile(r"^[A-Z0-9-]{1,8}$")
TYPE_RE = re.compile(r"^[A-Z]+$")
KEY_RE = re.compile(r"^[A-Z0-9]+$")
FORBIDDEN_VALUE_CHARS = set("$*,=\r\n")

# Message types
HELLO = "HELLO"
TEL = "TEL"
ACK = "ACK"
CMD = "CMD"
CFG = "CFG"
PING = "PING"

# Fault bits reported in TEL.F
FAULT_DHT = 1
FAULT_ULTRASONIC = 2
FAULT_TANK_DRY = 4
FAULT_MAX_RUN = 8

FAULT_NAMES = {
    FAULT_DHT: "DHT11 read failed",
    FAULT_ULTRASONIC: "Ultrasonic echo timeout",
    FAULT_TANK_DRY: "Pump stopped: tank dry",
    FAULT_MAX_RUN: "Pump stopped: maximum run time",
}


class ProtocolError(ValueError):
    """Raised for frames that are malformed or fail the checksum."""


@dataclass(frozen=True)
class Frame:
    type: str
    node: str
    seq: int
    fields: dict[str, str] = field(default_factory=dict)

    def get_float(self, key: str) -> float | None:
        value = self.fields.get(key)
        if value is None or value == "NA":
            return None
        try:
            return float(value)
        except ValueError:
            return None

    def get_int(self, key: str) -> int | None:
        number = self.get_float(key)
        return None if number is None else int(number)


def checksum(body: str) -> str:
    """XOR of all bytes in ``body`` as two uppercase hex digits."""
    value = 0
    for byte in body.encode("ascii"):
        value ^= byte
    return f"{value:02X}"


def encode(frame: Frame) -> str:
    """Serialise a frame to a newline-terminated string."""
    if not TYPE_RE.match(frame.type):
        raise ProtocolError(f"invalid type {frame.type!r}")
    if frame.node != BROADCAST and not NODE_ID_RE.match(frame.node):
        raise ProtocolError(f"invalid node id {frame.node!r}")
    if not 0 <= frame.seq <= 0xFFFF:
        raise ProtocolError(f"seq out of range: {frame.seq}")

    parts = [frame.type, frame.node, str(frame.seq)]
    for key, value in frame.fields.items():
        value = str(value)
        if not KEY_RE.match(key):
            raise ProtocolError(f"invalid key {key!r}")
        if not value or FORBIDDEN_VALUE_CHARS & set(value):
            raise ProtocolError(f"invalid value for {key}: {value!r}")
        parts.append(f"{key}={value}")

    body = ",".join(parts)
    line = f"${body}*{checksum(body)}\n"
    if len(line) > MAX_FRAME_LEN:
        raise ProtocolError(f"frame too long ({len(line)} bytes)")
    return line


def decode(line: str) -> Frame:
    """Parse one line into a Frame. Text before ``$`` is ignored."""
    start = line.find("$")
    if start < 0:
        raise ProtocolError("no start marker")
    raw = line[start + 1 :].strip()

    star = raw.rfind("*")
    if star < 0:
        raise ProtocolError("no checksum marker")
    body, received = raw[:star], raw[star + 1 :].upper()
    if len(received) != 2:
        raise ProtocolError("bad checksum length")
    try:
        expected = checksum(body)
    except UnicodeEncodeError as exc:
        raise ProtocolError("non-ascii frame") from exc
    if received != expected:
        raise ProtocolError(f"checksum mismatch (got {received}, expected {expected})")

    parts = body.split(",")
    if len(parts) < 3:
        raise ProtocolError("missing header fields")
    ftype, node, seq_text = parts[0], parts[1], parts[2]
    if not TYPE_RE.match(ftype):
        raise ProtocolError(f"invalid type {ftype!r}")
    if node != BROADCAST and not NODE_ID_RE.match(node):
        raise ProtocolError(f"invalid node id {node!r}")
    try:
        seq = int(seq_text)
    except ValueError as exc:
        raise ProtocolError(f"invalid seq {seq_text!r}") from exc
    if not 0 <= seq <= 0xFFFF:
        raise ProtocolError(f"seq out of range: {seq}")

    fields: dict[str, str] = {}
    for part in parts[3:]:
        key, sep, value = part.partition("=")
        if not sep or not KEY_RE.match(key):
            raise ProtocolError(f"invalid field {part!r}")
        fields[key] = value
    return Frame(ftype, node, seq, fields)


def describe_faults(mask: int) -> list[str]:
    return [name for bit, name in FAULT_NAMES.items() if mask & bit]


class SeqCounter:
    """Wrapping 16-bit sequence counter."""

    def __init__(self, start: int = 0) -> None:
        self._value = start & 0xFFFF

    def next(self) -> int:
        value = self._value
        self._value = (self._value + 1) & 0xFFFF
        return value
