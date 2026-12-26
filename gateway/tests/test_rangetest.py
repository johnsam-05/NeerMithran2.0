"""Range test sessions: phone GPS fixes matched to the packets the gateway hears."""

import asyncio
import time

from fastapi.testclient import TestClient

from neermithran.config import Config
from neermithran.rangetest import distance_m
from neermithran.service import Gateway

HOME = (8.7139, 77.7567)
# About 100 m north of HOME (1 degree of latitude is ~111.2 km).
NORTH_100M = (HOME[0] + 100 / 111195, HOME[1])


def make(tmp_path):
    gw = Gateway(Config(host="127.0.0.1", port=0, data_dir=tmp_path, dashboard_dir=tmp_path / "x",
                        weather_refresh_s=3600, control_interval_s=1))
    gw.rangetest.token = "secret-token"
    sent = []

    async def fake_send(text):
        sent.append(text)

    gw.rangetest._send = fake_send
    return gw, TestClient(gw.rangetest.app), sent


def test_distance_is_haversine():
    assert abs(distance_m(*HOME, *NORTH_100M) - 100) < 0.5
    assert distance_m(*HOME, *HOME) == 0


def test_phone_needs_the_token(tmp_path):
    gw, client, _ = make(tmp_path)
    assert client.get("/range/hello").status_code == 401
    assert client.get("/range/hello", headers={"X-Range-Token": "wrong"}).status_code == 401
    assert client.get("/range/hello", headers={"X-Range-Token": "secret-token"}).status_code == 200
    gw.db.close()


def test_packets_get_the_phone_position(tmp_path):
    gw, client, sent = make(tmp_path)
    headers = {"X-Range-Token": "secret-token"}
    r = client.post("/range/start", json={"lat": HOME[0], "lon": HOME[1], "acc": 4}, headers=headers)
    assert r.status_code == 200 and r.json()["active"]
    assert "started" in sent[-1]

    now_ms = time.time() * 1000
    r = client.post("/range/fixes", headers=headers, json={"fixes": [
        {"t": now_ms - 2000, "lat": HOME[0], "lon": HOME[1], "acc": 5},
        {"t": now_ms, "lat": NORTH_100M[0], "lon": NORTH_100M[1], "acc": 5},
    ]})
    assert r.status_code == 200
    gw.rangetest.on_frame("N01", 10)
    gw.rangetest.on_rssi("N01", -101)
    gw.rangetest.on_frame("SIM-L1", 3)            # other nodes are ignored

    s = client.get("/range/status", headers=headers).json()
    assert s["link"] == "up"
    assert s["packets"] == 1 and s["last_dbm"] == -101
    assert abs(s["distance_m"] - 100) < 1
    assert abs(s["farthest_heard_m"] - 100) < 1
    assert "Distance: 100 m" in gw.rangetest.tick_text()

    points = gw.rangetest.session_points(s["session"])
    assert points["packets"][0]["dbm"] == -101
    assert abs(points["packets"][0]["distance_m"] - 100) < 1
    assert [f["heard"] for f in points["track"]] == [True, True]
    gw.db.close()


def test_stop_ends_the_session_and_summarises(tmp_path):
    gw, client, sent = make(tmp_path)
    headers = {"X-Range-Token": "secret-token"}
    client.post("/range/start", json={"lat": HOME[0], "lon": HOME[1]}, headers=headers)
    session = gw.rangetest.session_id
    summary = asyncio.run(gw.rangetest.stop("Telegram"))
    assert "finished" in summary and "Stopped by Telegram" in summary
    assert not gw.rangetest.active
    assert gw.db.range_session(session)["stopped"] is not None
    assert gw.rangetest.token is None              # the link is closed too
    gw.db.close()


def test_packets_without_gps_have_no_distance(tmp_path):
    gw, client, _ = make(tmp_path)
    headers = {"X-Range-Token": "secret-token"}
    client.post("/range/start", json={"lat": HOME[0], "lon": HOME[1]}, headers=headers)
    gw.rangetest.on_frame("N01", 1)
    s = gw.rangetest.status()
    assert s["distance_m"] is None and s["farthest_heard_m"] is None
    assert "waiting for the phone's GPS" in gw.rangetest.tick_text()
    gw.db.close()


def test_tunnel_error_is_not_taken_for_the_link():
    from neermithran.rangetest import TUNNEL_URL

    error = 'failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": no such host'
    assert TUNNEL_URL.search(error) is None
    good = "INF |  https://calm-river-field-test.trycloudflare.com  |"
    assert TUNNEL_URL.search(good).group(0) == "https://calm-river-field-test.trycloudflare.com"
