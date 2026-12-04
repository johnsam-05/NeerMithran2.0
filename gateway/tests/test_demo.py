"""Demo mode driving "real" hardware: a simulated field posing as a serial link."""

import pytest

from neermithran.simulator import SimulatorTransport
from neermithran.threshold import MIN_THRESHOLD
from tests.test_api import client, wait_for  # noqa: F401  (fixture)


class FakeHardware(SimulatorTransport):
    """Same virtual nodes, but the gateway treats them as real (not 'simulator')."""

    name = "serial:FAKE"


@pytest.fixture
def hw(client):  # noqa: F811
    gw = client.gateway
    client.put("/api/settings/link", json={"serial_port": "", "simulator": False})
    gw.link.attach(FakeHardware())
    # (through the API: the database belongs to the gateway's thread)
    wait_for(lambda: {"SIM-L1", "SIM-L2", "SIM-W1"} <= {n["id"] for n in client.get("/api/nodes").json()})
    for node_id in ("SIM-L1", "SIM-L2", "SIM-W1"):
        extra = {"tank_height_cm": 100} if node_id == "SIM-W1" else {}
        assert client.patch(f"/api/nodes/{node_id}", json={"registered": True, **extra}).status_code == 200
    assert not any(n["simulated"] for n in client.get("/api/nodes").json())
    wait_for(lambda: zone(client)["decision"].get("soil_pct") is not None)
    return client


def zone(c, zone_id="Z1"):
    return c.get("/api/zones").json()[[z["id"] for z in c.get("/api/zones").json()].index(zone_id)]


def demo(c, **changes):
    res = c.put("/api/demo", json=changes)
    assert res.status_code == 200, res.text
    return res.json()


def test_weather_scenarios_move_the_real_threshold(hw):
    state = demo(hw, active=True, scenario="rain_tomorrow", speed=20, soil={"Z1": 20})
    assert state["active"] and [z["id"] for z in state["zones"]] == ["Z1"]
    weather = hw.get("/api/weather").json()
    assert weather["demo"] and weather["source"] == "live" and weather["tomorrow"]["rain_mm"] == 25
    wait_for(lambda: zone(hw)["decision"]["threshold"]["value"] == MIN_THRESHOLD)
    assert not zone(hw)["pump_on"]  # 20 % soil, but rain is coming: hold off

    demo(hw, scenario="summer")
    wait_for(lambda: zone(hw)["decision"]["threshold"]["value"] > 40)
    wait_for(lambda: zone(hw)["pump_on"], timeout=5)  # the "real" pump starts
    stop_at = zone(hw)["decision"]["threshold"]["stop_at"]
    # virtual soil rises while the pump runs, then the pump stops by itself
    wait_for(lambda: not zone(hw)["pump_on"] and zone(hw)["decision"]["soil_pct"] >= stop_at, timeout=10)


def latest_soil(c, node_id="SIM-L1"):
    node = next(n for n in c.get("/api/nodes").json() if n["id"] == node_id)
    return node["latest"]["soil_pct"] if node["latest"] else None


def test_virtual_soil_reaches_charts_and_rain_wets_it(hw):
    demo(hw, active=True, scenario="raining", speed=20, soil={"Z1": 30})
    first = hw.get("/api/demo").json()["zones"][0]["soil"]
    wait_for(lambda: hw.get("/api/demo").json()["zones"][0]["soil"] > first + 5, timeout=5)
    # readings stored from the real soil sensors carry the virtual value
    wait_for(lambda: (soil := latest_soil(hw)) is not None and soil > first + 5, timeout=5)


def test_blackout_stages(hw):
    demo(hw, active=True, blackout="cached")
    w = hw.get("/api/weather").json()
    assert w["source"] == "cached" and not w["online"] and w["tomorrow"]
    assert hw.get("/api/status").json()["internet"] is False
    demo(hw, blackout="predicted")
    assert hw.get("/api/weather").json()["source"] in ("predicted", "static")  # no trained model in tests
    demo(hw, blackout="static")
    w = hw.get("/api/weather").json()
    assert w["source"] == "static" and w["tomorrow"] is None
    wait_for(lambda: zone(hw)["decision"]["threshold"]["source"] == "static")
    events = [e["message"] for e in hw.get("/api/events").json()]
    assert any("[DEMO] Internet blackout" in m for m in events)


def test_tank_override_blocks_pump(hw):
    demo(hw, active=True, tank_pct=0)
    d = wait_for(lambda: "Tank at 0%" in zone(hw)["decision"]["reason"] and zone(hw)["decision"])
    assert d["level"] == "critical" and not zone(hw)["pump_on"]
    demo(hw, tank_real=True)
    wait_for(lambda: "Tank" not in zone(hw)["decision"]["reason"])


def test_field_unit_failure_and_recovery(hw):
    demo(hw, active=True, node_down=True)
    nodes = {n["id"]: n for n in hw.get("/api/nodes").json()}
    assert not nodes["SIM-W1"]["online"] and not nodes["SIM-L1"]["online"]
    wait_for(lambda: "No pump node online" in zone(hw)["decision"]["reason"])
    events = [e["message"] for e in hw.get("/api/events").json()]
    assert any("went offline (field unit failure (demo))" in m for m in events)
    demo(hw, node_down=False)
    wait_for(lambda: all(n["online"] for n in hw.get("/api/nodes").json() if n["registered"]))


def test_end_demo_restores_real_data(hw):
    demo(hw, active=True, scenario="summer", blackout="cached", tank_pct=5, node_down=True)
    state = demo(hw, active=False)
    assert not state["active"] and state["tank_pct"] is None and state["blackout"] == "off"
    weather = hw.get("/api/weather").json()
    assert not weather.get("demo")
    wait_for(lambda: all(n["online"] for n in hw.get("/api/nodes").json() if n["registered"]))
    messages = [e["message"] for e in hw.get("/api/events").json()]
    assert messages[0] == "[DEMO] Demo mode ended: real weather and sensors are back" or any(
        "Demo mode ended" in m for m in messages[:5])


def test_validation_and_access(hw):
    assert hw.put("/api/demo", json={"scenario": "volcano", "active": True}).status_code == 400
    assert hw.put("/api/demo", json={"speed": 3}).status_code == 400
    assert hw.put("/api/demo", json={"temp_max": 90}).status_code == 422
    hw.post("/api/users", json={"username": "amma", "password": "secret1", "role": "user"})
    hw.post("/api/auth/logout")
    hw.post("/api/auth/login", json={"username": "amma", "password": "secret1"})
    assert hw.get("/api/demo").status_code == 200  # everyone sees the DEMO banner
    assert hw.put("/api/demo", json={"active": True}).status_code == 403
