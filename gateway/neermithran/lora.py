"""LoRa airtime and channel capacity: how many nodes can one gateway serve?

Time on air uses Semtech's standard formula for LoRa packets (SX127x / LLCC68
data sheets, explicit header, CRC on). Capacity uses the pure-ALOHA model:
nodes transmit whenever their report is due, so two messages are lost when
they overlap in time. That ignores the capture effect (the stronger of two
overlapping packets often survives), so the numbers are on the safe side.

Everything here is a calculation, not a measurement; the dashboard labels it
that way.
"""

from __future__ import annotations

import math

SPREADING_FACTORS = (7, 8, 9, 10, 11)  # the LLCC68 in the E220 goes up to SF11 at 125 kHz
BANDWIDTHS_KHZ = (125, 250, 500)
PREAMBLE_SYMBOLS = 8
TARGETS = (0.99, 0.95, 0.90)


def symbol_time(sf: int, bw_hz: float) -> float:
    return (2 ** sf) / bw_hz


def bit_rate(sf: int, bw_hz: float, cr: int = 1) -> float:
    """Raw LoRa bit rate in bit/s (``cr`` 1..4 = coding rate 4/5..4/8)."""
    return sf * bw_hz / (2 ** sf) * 4 / (4 + cr)


def time_on_air(
    payload_bytes: int,
    sf: int,
    bw_hz: float,
    cr: int = 1,
    preamble: int = PREAMBLE_SYMBOLS,
    explicit_header: bool = True,
    crc: bool = True,
) -> float:
    """Seconds one packet occupies the channel."""
    if not 6 <= sf <= 12:
        raise ValueError("spreading factor must be 6-12")
    if not 1 <= cr <= 4:
        raise ValueError("coding rate must be 1-4 (4/5-4/8)")
    t_sym = symbol_time(sf, bw_hz)
    low_rate_optimise = t_sym > 0.016  # mandatory above 16 ms per symbol
    numerator = 8 * payload_bytes - 4 * sf + 28 + 16 * int(crc) - 20 * int(not explicit_header)
    denominator = 4 * (sf - 2 * int(low_rate_optimise))
    payload_symbols = 8 + max(math.ceil(numerator / denominator) * (cr + 4), 0)
    return (preamble + 4.25) * t_sym + payload_symbols * t_sym


def delivery_rate(nodes: int, airtime_s: float, interval_s: float) -> float:
    """Chance that one message survives when ``nodes`` share the channel.

    Pure ALOHA: a message is lost if any other node starts sending within
    one airtime before or after it.
    """
    others = max(0, nodes - 1)
    return math.exp(-2 * others * airtime_s / interval_s)


def max_nodes(target: float, airtime_s: float, interval_s: float) -> int:
    """Largest number of nodes that still gets ``target`` of messages through."""
    if not 0 < target < 1:
        raise ValueError("target must be between 0 and 1")
    return 1 + math.floor(-math.log(target) * interval_s / (2 * airtime_s))


def plan(
    sf: int = 9,
    bw_khz: float = 125,
    cr: int = 1,
    payload_bytes: int = 60,
    interval_s: float = 300,
    nodes: int = 20,
) -> dict:
    """Everything the dashboard's capacity planner shows."""
    bw_hz = bw_khz * 1000
    airtime = time_on_air(payload_bytes, sf, bw_hz, cr)
    capacity = {f"{round(t * 100)}": max_nodes(t, airtime, interval_s) for t in TARGETS}
    top = max(nodes * 2, round(capacity["95"] * 1.6), 10)
    step = max(1, top // 60)
    curve = [
        {"nodes": n, "delivery_pct": round(delivery_rate(n, airtime, interval_s) * 100, 2)}
        for n in range(1, top + 1, step)
    ]
    return {
        "inputs": {
            "sf": sf,
            "bw_khz": bw_khz,
            "cr": cr,
            "payload_bytes": payload_bytes,
            "interval_s": interval_s,
            "nodes": nodes,
        },
        "bit_rate_bps": round(bit_rate(sf, bw_hz, cr)),
        "airtime_ms": round(airtime * 1000, 1),
        "node_busy_pct": round(airtime / interval_s * 100, 4),
        "channel_load_pct": round(nodes * airtime / interval_s * 100, 2),
        "delivery_pct": round(delivery_rate(nodes, airtime, interval_s) * 100, 2),
        "max_nodes": capacity,
        "curve": curve,
    }
