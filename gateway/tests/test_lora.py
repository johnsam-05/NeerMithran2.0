import math

import pytest

from neermithran import lora


@pytest.mark.parametrize(
    "payload, sf, bw, expected_ms",
    [
        (20, 7, 125_000, 56.6),    # Semtech calculator reference values
        (60, 9, 125_000, 369.7),
        (20, 11, 125_000, 741.4),  # low data rate optimisation kicks in
        (60, 7, 500_000, 28.2),
    ],
)
def test_time_on_air_matches_reference(payload, sf, bw, expected_ms):
    assert lora.time_on_air(payload, sf, bw) * 1000 == pytest.approx(expected_ms, abs=0.1)


def test_longer_packets_and_slower_settings_take_longer():
    assert lora.time_on_air(80, 9, 125_000) > lora.time_on_air(40, 9, 125_000)
    assert lora.time_on_air(60, 10, 125_000) > lora.time_on_air(60, 9, 125_000)
    assert lora.time_on_air(60, 9, 250_000) < lora.time_on_air(60, 9, 125_000)


def test_bit_rate():
    assert lora.bit_rate(9, 125_000) == pytest.approx(1757.8, abs=0.1)


def test_one_node_never_collides():
    assert lora.delivery_rate(1, 0.4, 60) == 1.0


def test_delivery_drops_with_more_nodes_and_max_nodes_is_consistent():
    airtime, interval = 0.37, 300
    assert lora.delivery_rate(50, airtime, interval) < lora.delivery_rate(10, airtime, interval)
    n = lora.max_nodes(0.99, airtime, interval)
    assert lora.delivery_rate(n, airtime, interval) >= 0.99
    assert lora.delivery_rate(n + 1, airtime, interval) < 0.99


def test_plan_summary():
    p = lora.plan(sf=9, bw_khz=125, payload_bytes=60, interval_s=300, nodes=20)
    assert p["airtime_ms"] == pytest.approx(369.7, abs=0.1)
    assert p["delivery_pct"] == pytest.approx(math.exp(-2 * 19 * 0.3697 / 300) * 100, abs=0.01)
    assert p["max_nodes"]["99"] < p["max_nodes"]["95"] < p["max_nodes"]["90"]
    assert p["curve"][0] == {"nodes": 1, "delivery_pct": 100.0}


def test_bad_settings_are_refused():
    with pytest.raises(ValueError):
        lora.time_on_air(20, 13, 125_000)
    with pytest.raises(ValueError):
        lora.max_nodes(1.0, 0.1, 60)
