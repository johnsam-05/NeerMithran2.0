"""End-to-end: API + gateway service + simulated field, no hardware or internet."""

import time

import pytest
from fastapi.testclient import TestClient

from neermithran import insights, simulator
from neermithran.api import create_app
from neermithran.config import Config
from neermithran.service import Gateway
from neermithran.weather import WeatherService


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(simulator, "TICK_S", 0.05)

    async def offline_refresh(self, client=None):
        self.last_attempt = time.time()
        self.last_error = "offline (test)"
        return False

    monkeypatch.setattr(WeatherService, "refresh", offline_refresh)

    async def no_archive(*args, **kwargs):
        raise OSError("offline (test)")

    monkeypatch.setattr(insights, "fetch_history", no_archive)
    config = Config(
        host="127.0.0.1",
        port=0,
        data_dir=tmp_path,
        dashboard_dir=tmp_path / "no-dashboard",
        weather_refresh_s=3600,
        control_interval_s=0.1,
    )
    gateway = Gateway(config)
    gateway.db.set_setting("link", {"serial_port": "", "simulator": True})
    with TestClient(create_app(gateway)) as test_client:
        test_client.gateway = gateway
        assert test_client.post("/api/auth/setup", json={"username": "admin", "password": "secret1"}).status_code == 200
        yield test_client


def wait_for(predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


def test_simulated_nodes_appear_with_readings(client):
    nodes = wait_for(lambda: [n for n in client.get("/api/nodes").json() if n["latest"]])
    ids = {n["id"] for n in client.get("/api/nodes").json()}
    assert {"SIM-L1", "SIM-L2", "SIM-W1"} <= ids
    assert all(n["simulated"] and n["registered"] for n in nodes)
    land = next(n for n in client.get("/api/nodes").json() if n["id"] == "SIM-L1")
    assert 0 <= land["latest"]["soil_pct"] <= 100


def test_overview_reports_static_weather_when_offline(client):
    data = client.get("/api/overview").json()
    assert data["weather"]["source"] == "static"
    assert data["status"]["internet"] is False
    assert any(z["id"] == "SIM" for z in data["zones"])


def test_manual_pump_drives_simulated_water_node(client):
    wait_for(lambda: any(n["id"] == "SIM-W1" and n["online"] for n in client.get("/api/nodes").json()))
    zone = client.post("/api/zones/SIM/pump", json={"on": True, "minutes": 2}).json()
    assert zone["mode"] == "manual"
    wait_for(lambda: client.get("/api/zones").json()[-1]["pump_on"] or
             next(z for z in client.get("/api/zones").json() if z["id"] == "SIM")["pump_on"])
    client.post("/api/zones/SIM/pump", json={"on": False})
    wait_for(lambda: not next(z for z in client.get("/api/zones").json() if z["id"] == "SIM")["pump_on"])
    messages = [e["message"] for e in client.get("/api/events").json()]
    assert any("pump ON" in m for m in messages)


def test_zone_settings_validation(client):
    assert client.patch("/api/zones/Z1", json={"crop": "tomato"}).json()["base"] == 40
    assert client.patch("/api/zones/Z1", json={"base_override": 50}).json()["base"] == 50
    assert client.patch("/api/zones/Z1", json={"clear_base_override": True}).json()["base"] == 40
    assert client.patch("/api/zones/Z1", json={"crop": "rubber"}).status_code == 400
    assert client.patch("/api/zones/NOPE", json={"name": "x"}).status_code == 404


def test_location_and_link_settings(client):
    loc = {"name": "Test farm", "latitude": 8.7, "longitude": 77.7}
    assert client.put("/api/settings/location", json=loc).json() == loc
    assert client.get("/api/settings").json()["location"] == loc
    assert client.put("/api/settings/link", json={"serial_port": "COM5;rm", "simulator": True}).status_code == 400

    client.put("/api/settings/link", json={"serial_port": "", "simulator": False})
    assert not [n for n in client.get("/api/nodes").json() if n["simulated"]]


def test_timed_manual_run_returns_to_auto(client):
    wait_for(lambda: any(n["id"] == "SIM-W1" and n["online"] for n in client.get("/api/nodes").json()))
    client.post("/api/zones/SIM/pump", json={"on": True, "minutes": 0.01})
    wait_for(lambda: next(z for z in client.get("/api/zones").json() if z["id"] == "SIM")["mode"] == "auto")
    messages = [e["message"] for e in client.get("/api/events").json()]
    assert any("back to automatic" in m for m in messages)


def test_stop_keeps_manual_off(client):
    client.post("/api/zones/SIM/pump", json={"on": False})
    time.sleep(0.4)
    assert next(z for z in client.get("/api/zones").json() if z["id"] == "SIM")["mode"] == "manual"


def test_readings_csv_export(client):
    wait_for(lambda: client.get("/api/nodes/SIM-L1/readings").json())
    resp = client.get("/api/nodes/SIM-L1/readings.csv?hours=1")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    lines = resp.text.strip().splitlines()
    assert lines[0].startswith("time,soil_raw,soil_pct")
    assert len(lines) >= 2
    assert client.get("/api/nodes/NOPE/readings.csv").status_code == 404


def test_water_report_needs_history_then_works(client):
    assert client.get("/api/insights/water?zone=Z1").status_code == 409
    resp = client.post("/api/insights/update")
    assert resp.status_code == 503  # no internet, nothing stored

    from tests.test_backtest import weather

    loc = client.gateway.location()
    client.gateway.db.save_history(loc["latitude"], loc["longitude"], weather(400, rain_every=5, rain_mm=12.0))
    report = client.get("/api/insights/water?zone=Z1&months=6&acres=2").json()
    assert report["zone"]["id"] == "Z1"
    assert set(report["strategies"]) == {"timer", "fixed", "dynamic"}
    assert report["period"]["start"].endswith("-01")
    assert report["model"]["area_m2"] == pytest.approx(2 * 4046.86)

    status = client.get("/api/insights/status").json()
    assert status["history"]["days"] == 400
    assert status["model"] is None  # needs two years


def test_network_health_measures_frames_and_commands(client):
    wait_for(lambda: [n for n in client.get("/api/network").json()["nodes"] if n["received"] >= 3])
    client.post("/api/zones/SIM/pump", json={"on": True, "minutes": 1})
    net = wait_for(lambda: [n for n in client.get("/api/network").json()["nodes"] if n["node_id"] == "SIM-W1" and n["confirmed"]])
    w1 = net[0]
    assert w1["simulated"] and w1["via"] == "simulator"
    assert w1["delivery_pct"] == 100.0 and w1["confirm_ms_median"] is not None
    assert client.get("/api/network").json()["avg_frame_bytes"] > 20

    plan = client.get("/api/network/plan?sf=9&bw=125&payload=60&interval=300&nodes=20").json()
    assert plan["airtime_ms"] > 300 and plan["max_nodes"]["99"] > 1
    assert client.get("/api/network/plan?bw=100").status_code == 400

    assert client.post("/api/network/reset").status_code == 204
