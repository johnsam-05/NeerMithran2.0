"""One water node with two pumps, zones that only measure, and batteries."""

import asyncio
import sqlite3
import time

import pytest

from neermithran.calibration import battery_percent
from neermithran.config import Config
from neermithran.db import Database
from neermithran.link import CommandRejected
from neermithran.protocol import Frame
from neermithran.service import Gateway
from tests.test_api import client, wait_for  # noqa: F401  (fixture)


class Line:
    name = "serial:TEST"


class FakeLink:
    """Records commands; the water node answers OK unless told otherwise."""

    def __init__(self):
        self.sent, self.pings, self.reject = [], [], None

    async def request(self, node, ftype, fields):
        self.sent.append((node, ftype, dict(fields)))
        if self.reject:
            raise CommandRejected(node, self.reject)

    def commands(self):
        return [(node, fields) for node, ftype, fields in self.sent if ftype == "CMD"]


@pytest.fixture
def farm(tmp_path):
    """Zones 1 and 2 watered by W01 (two pumps), zone 3 only measuring."""
    gw = Gateway(Config(host="127.0.0.1", port=0, data_dir=tmp_path, dashboard_dir=tmp_path / "x",
                        weather_refresh_s=3600, control_interval_s=1))
    gw._seed_defaults()
    fake = FakeLink()
    gw.link.request = fake.request
    gw.link.send = lambda node, ftype, fields=None: fake.pings.append((node, ftype))
    gw.fake = fake
    gw.db.create_zone("Z2", "Zone 2")
    gw.db.create_zone("Z3", "Zone 3")
    for node_id, zone, caps in [("N01", "Z1", "SOIL+BAT"), ("N02", "Z2", "SOIL+BAT"), ("N03", "Z3", "SOIL+BAT"),
                                ("W01", "Z1", "TANK+PUMP+PUMP2")]:
        gw.db.create_node(node_id)
        gw.db.update_node(node_id, zone_id=zone, registered=1, capabilities=caps, report_interval_s=10,
                          tank_height_cm=100, name=node_id)
    gw.db.update_zone("Z2", pump_node_id="W01", pump_ch=2)
    gw.db.update_zone("Z3", monitor_only=1)
    yield gw
    gw.db.close()


def soil(gw, node, pct, **extra):
    raw = round(1023 - pct / 100 * 723)
    gw.on_frame(Frame("TEL", node, 1, {"SR": str(raw), "F": "0", **extra}), Line())


def water(gw, p="0", p2="0", distance="20"):
    gw.on_frame(Frame("TEL", "W01", 1, {"D": distance, "P": p, "P2": p2, "F": "0"}), Line())


def test_each_zone_drives_its_own_pump(farm):
    async def scenario():
        water(farm)
        soil(farm, "N01", 80)      # zone 1 wet, zone 2 dry
        soil(farm, "N02", 5)
        await farm.control_all()
        assert farm.fake.commands() == [("W01", {"PUMP2": 1, "DUR": 60})]
        assert farm.zone_runtime("Z2").pump_on and not farm.zone_runtime("Z1").pump_on
        lease = farm.zone_runtime("Z2").lease_until

        for _ in range(3):
            soil(farm, "N01", 5)   # now zone 1 is dry too
        await farm.control_all()
        assert farm.fake.commands()[1:] == [("W01", {"PUMP": 1, "DUR": 60})]
        assert farm.zone_runtime("Z2").lease_until == lease

        for _ in range(3):
            soil(farm, "N02", 90)  # zone 2 is done, zone 1 goes on
        await farm.control_all()
        assert farm.fake.commands()[2:] == [("W01", {"PUMP2": 0})]
        assert farm.zone_runtime("Z1").pump_on and not farm.zone_runtime("Z2").pump_on
    asyncio.run(scenario())


def test_telemetry_updates_each_zone_from_its_own_pump(farm):
    async def scenario():
        water(farm, p="0", p2="1")
        assert not farm.zone_runtime("Z1").pump_on and farm.zone_runtime("Z2").pump_on
        water(farm, p="1", p2="0")
        assert farm.zone_runtime("Z1").pump_on and not farm.zone_runtime("Z2").pump_on
        assert farm.zone_runtime("Z2").run_started is None
    asyncio.run(scenario())


def test_low_tank_blocks_both_zones(farm):
    async def scenario():
        water(farm, distance="97")     # 3 % left
        soil(farm, "N01", 5)
        soil(farm, "N02", 5)
        await farm.control_all()
        assert farm.fake.commands() == []
        for zone in ("Z1", "Z2"):
            assert farm.zone_runtime(zone).decision["level"] == "critical"
            assert farm.zone_runtime(zone).decision["tank_pct"] == 3
    asyncio.run(scenario())


def test_monitor_only_zone_measures_without_pump_or_warnings(farm):
    async def scenario():
        farm.started_at -= 600
        water(farm)
        soil(farm, "N03", 4)
        await farm.control_zone("Z3")
        view = farm.zone_view(farm.db.get_zone("Z3"))
        assert view["monitor_only"] and view["pump_unit"] is None
        assert view["decision"]["soil_pct"] == pytest.approx(4, abs=0.2)
        assert view["decision"]["want_on"] is None and view["decision"]["level"] == "info"
        farm.online["N03"] = False         # carried out of range: no pump warning either
        await farm.control_zone("Z3")
        assert farm.fake.commands() == []
        assert not [e for e in farm.db.recent_events(50) if e["kind"] == "decision"]
        with pytest.raises(ValueError):
            await farm.manual_pump("Z3", True, 5)
    asyncio.run(scenario())


def test_pump_conflicts_are_refused(farm):
    async def scenario():
        for changes in ({"pump_node_id": "W01", "pump_ch": 1},      # Z1 uses it by being in its zone
                        {"pump_node_id": "W01", "pump_ch": 2},      # Z2 uses it explicitly
                        {"pump_node_id": "N01"}, {"pump_node_id": "NOPE"}):
            with pytest.raises(ValueError):
                farm.update_zone("Z3", {"monitor_only": False, **changes})
        assert farm.db.get_zone("Z3")["monitor_only"] == 1
        farm.db.update_node("W01", capabilities="TANK+PUMP")        # a one-pump node
        assert farm.pump_for(farm.db.get_zone("Z2"))[0] is None
        with pytest.raises(ValueError, match="no pump 2"):
            farm.update_zone("Z2", {"pump_ch": 2})
    asyncio.run(scenario())


def test_running_pump_is_stopped_when_its_zone_changes(farm):
    async def scenario():
        water(farm, p2="1")
        assert farm.zone_runtime("Z2").pump_on
        farm.update_zone("Z2", {"monitor_only": True})
        await asyncio.sleep(0.01)
        assert ("W01", {"PUMP2": 0}) in farm.fake.commands()
        assert not farm.zone_runtime("Z2").pump_on
        water(farm, p2="1")                 # nobody's pump now
        assert not farm.zone_runtime("Z2").pump_on
    asyncio.run(scenario())


def test_deleting_the_water_node_frees_the_zones(farm):
    async def scenario():
        farm.delete_node("W01")
        assert farm.db.get_zone("Z2")["pump_node_id"] is None and farm.db.get_zone("Z2")["pump_ch"] == 1
    asyncio.run(scenario())


def test_old_all_in_one_node_works_as_before(farm):
    async def scenario():
        farm.delete_node("W01")
        farm.db.update_node("N01", capabilities="SOIL+DHT+TANK+PUMP")
        frame = {"SR": "980", "T": "31.0", "H": "60", "D": "20", "P": "0", "F": "0", "UP": "9"}
        farm.on_frame(Frame("TEL", "N01", 1, frame), Line())
        await farm.control_zone("Z1")
        assert farm.fake.commands() == [("N01", {"PUMP": 1, "DUR": 60})]
        farm.on_frame(Frame("TEL", "N01", 2, {**frame, "P": "1"}), Line())
        assert farm.zone_runtime("Z1").pump_on
        latest = farm.db.latest_reading("N01")
        assert latest["battery_v"] is None and latest["battery_pct"] is None and latest["pump2"] is None
        assert farm.fake.pings == []
    asyncio.run(scenario())


def test_lost_hello_is_asked_for_again(farm):
    async def scenario():
        for seq in range(3):
            farm.on_frame(Frame("TEL", "N07", seq, {"SR": "700", "F": "0"}), Line())
        assert farm.fake.pings == [("N07", "PING")]     # once, not on every report
    asyncio.run(scenario())


def test_reflashed_node_gives_up_its_old_pump(farm):
    async def scenario():
        farm.db.update_node("N01", capabilities="SOIL+DHT+TANK+PUMP")      # it was the all-in-one node
        water(farm)
        soil(farm, "N01", 5, BV="3.90")                                    # now a soil node; its HELLO was lost
        soil(farm, "N01", 5, BV="3.90")
        assert farm.fake.pings == [("N01", "PING")]
        farm.on_frame(Frame("HELLO", "N01", 3, {"FW": "2.1.0", "CAP": "SOIL+DHT+BAT", "INT": "20", "DRY": "0"}), Line())
        await farm.control_zone("Z1")
        assert farm.fake.commands() == [("W01", {"PUMP": 1, "DUR": 60})]
    asyncio.run(scenario())


# ---- battery ----------------------------------------------------------------------
def test_battery_percent():
    assert battery_percent(None) is None
    assert battery_percent(0.3) is None        # nothing connected
    assert battery_percent(2.9) == 0
    assert battery_percent(3.75) == 50
    assert battery_percent(4.2) == 100
    values = [battery_percent(3.2 + i / 100) for i in range(100)]
    assert values == sorted(values)


def battery_events(gw):
    return [e["level"] for e in reversed(gw.db.recent_events(100)) if e["kind"] == "battery"]


def test_low_battery_warns_once_and_rearms(farm):
    async def scenario():
        soil(farm, "N01", 50, BV="3.45")
        assert battery_events(farm) == []           # one reading is not enough
        for _ in range(6):
            soil(farm, "N01", 50, BV="3.45")
        assert battery_events(farm) == ["warning"]
        assert farm.db.latest_reading("N01")["battery_pct"] == 7.5
        for _ in range(4):
            soil(farm, "N01", 50, BV="3.62")        # 24 %: still low, no new message
        for _ in range(4):
            soil(farm, "N01", 50, BV="3.50")
        assert battery_events(farm) == ["warning"]
        for _ in range(4):
            soil(farm, "N01", 50, BV="3.90")
        assert battery_events(farm) == ["warning", "info"]
        for _ in range(4):
            soil(farm, "N01", 50, BV="NA")          # battery sense failed: no number, no alarm
        assert farm.db.latest_reading("N01")["battery_pct"] is None
        assert battery_events(farm) == ["warning", "info"]
    asyncio.run(scenario())


# ---- upgrade of an existing database -----------------------------------------------
def test_database_from_an_older_version_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE zones (id TEXT PRIMARY KEY, name TEXT NOT NULL, crop TEXT NOT NULL DEFAULT 'general',
            base_override REAL, mode TEXT NOT NULL DEFAULT 'auto', created_at REAL NOT NULL);
        CREATE TABLE readings (id INTEGER PRIMARY KEY AUTOINCREMENT, node_id TEXT NOT NULL, ts REAL NOT NULL,
            soil_raw INTEGER, soil_pct REAL, temperature REAL, humidity REAL, distance_cm REAL, tank_pct REAL,
            pump INTEGER, faults INTEGER NOT NULL DEFAULT 0);
        INSERT INTO zones(id, name, created_at) VALUES('Z1', 'My field', 1);
        INSERT INTO readings(node_id, ts, soil_raw, pump) VALUES('N01', 5, 600, 1);
    """)
    old.commit()
    old.close()
    for _ in range(2):                         # the second time nothing is left to add
        db = Database(path)
        zone = db.get_zone("Z1")
        assert (zone["name"], zone["pump_node_id"], zone["pump_ch"], zone["monitor_only"]) == ("My field", None, 1, 0)
        reading = db.latest_reading("N01")
        assert reading["soil_raw"] == 600 and reading["battery_v"] is None
        db.close()
    db = Database(path)
    db.add_reading({"node_id": "N01", "ts": time.time(), "battery_v": 3.9, "battery_pct": 75, "pump2": 0})
    assert db.latest_reading("N01")["battery_pct"] == 75
    db.close()


# ---- through the API, with the simulator --------------------------------------------
def test_simulator_shows_two_pumps_and_a_measuring_zone(client):  # noqa: F811
    def zones():
        return {z["id"]: z for z in client.get("/api/zones").json()}

    wait_for(lambda: len([n for n in client.get("/api/nodes").json() if n["online"]]) == 4)
    wait_for(lambda: zones()["SIM2"]["decision"].get("pump_node") == "SIM-W1")
    assert (zones()["SIM"]["pump_unit_ch"], zones()["SIM2"]["pump_unit_ch"]) == (1, 2)
    assert zones()["SIM3"]["monitor_only"]
    assert client.post("/api/zones/SIM/pump", json={"on": False}).status_code == 200
    assert client.post("/api/zones/SIM2/pump", json={"on": True, "minutes": 2}).status_code == 200
    wait_for(lambda: zones()["SIM2"]["pump_on"] and not zones()["SIM"]["pump_on"])
    assert client.post("/api/zones/SIM3/pump", json={"on": True, "minutes": 2}).status_code == 409
    assert client.patch("/api/zones/SIM3", json={"monitor_only": False, "pump_node_id": "SIM-W1", "pump_ch": 2}).status_code == 400
    battery = {n["id"]: n["latest"]["battery_pct"] for n in client.get("/api/nodes").json()}
    assert battery["SIM-L3"] and battery["SIM-W1"] is None
    assert "battery_pct" in client.get("/api/nodes/SIM-L3/readings.csv").text.splitlines()[0]


def test_sleep_follows_the_report_interval(farm):
    farm.db.update_node("N02", capabilities="SOIL+BAT+SLP", report_interval_s=59)
    assert not farm.link.sleeps("N02")
    farm.db.update_node("N02", report_interval_s=60)
    assert farm.link.sleeps("N02")
    assert farm.node_view(farm.db.get_node("N02"))["sleeps"] is True
    farm.db.update_node("W01", report_interval_s=300)
    assert not farm.link.sleeps("W01")  # the pumps' node never sleeps
    assert not farm.link.sleeps("N99")


def test_a_sleeping_nodes_soil_value_is_used_at_once(farm):
    async def scenario():
        farm.db.update_node("N02", capabilities="SOIL+BAT+SLP", report_interval_s=300)
        for pct in (20, 20, 20, 70):
            soil(farm, "N02", pct, BV="3.9")
            soil(farm, "N01", pct, BV="3.9")
        assert farm.db.latest_reading("N02")["soil_pct"] == pytest.approx(70, abs=0.2)
        assert farm.db.latest_reading("N01")["soil_pct"] == pytest.approx(20, abs=0.2)  # awake: filtered
        farm.calibrate_soil("N02", "wet")
        assert farm.db.get_node("N02")["soil_wet_raw"] == farm.db.latest_reading("N02")["soil_raw"]

    asyncio.run(scenario())


def test_a_sleeping_node_is_not_called_offline_too_early(farm):
    farm.db.update_node("N01", report_interval_s=300)
    limit = farm._offline_after(farm.db.get_node("N01"))
    assert 3 * (300 + 3.2) < limit < 4 * 300         # three late reports are still fine


def test_two_lost_reports_do_not_make_a_fast_soil_node_offline(farm):
    farm.db.update_node("N02", report_interval_s=5)
    assert farm._offline_after(farm.db.get_node("N02")) > 3 * (5 + 3.2)   # it adds up to 3.2 s


def test_watering_still_uses_a_sleeping_nodes_last_report(farm):
    farm.db.update_node("N02", capabilities="SOIL+BAT+SLP", report_interval_s=300)
    now = time.time()
    farm.online["N02"] = True
    node = farm.db.get_node("N02")
    assert farm._fresh(node, {"ts": now - 290}, now)
    assert not farm._fresh(node, {"ts": now - 1100}, now)


def test_failed_tank_sensor_stops_automatic_watering(farm):
    async def scenario():
        water(farm)
        soil(farm, "N01", 5)
        await farm.control_zone("Z1")
        assert farm.zone_runtime("Z1").pump_on
        for _ in range(3):                          # one lost echo is bridged, three are not
            water(farm, p="1", distance="NA")
        await farm.control_zone("Z1")
        assert farm.fake.commands()[-1] == ("W01", {"PUMP": 0})
        assert "tank sensor" in farm.zone_runtime("Z1").decision["reason"]
        farm.db.update_node("W01", tank_height_cm=None)      # no tank set up: nothing to protect
        await farm.control_zone("Z1")
        assert farm.fake.commands()[-1] == ("W01", {"PUMP": 1, "DUR": 60})
    asyncio.run(scenario())


def test_pump_is_not_shown_on_when_its_node_is_gone(farm):
    async def scenario():
        water(farm, p="1", p2="1")
        farm.on_link_down("serial:TEST", ["W01"])
        assert not farm.zone_runtime("Z1").pump_on and not farm.zone_runtime("Z2").pump_on
        water(farm, p="0", p2="1")                  # back again: its own report counts
        assert farm.zone_runtime("Z2").pump_on and not farm.zone_runtime("Z1").pump_on
    asyncio.run(scenario())


def test_no_soil_warning_while_a_sleeping_node_has_not_reported_since_the_start(farm):
    async def scenario():
        farm.db.update_node("N01", capabilities="SOIL+BAT+SLP", report_interval_s=300)
        water(farm)
        await farm.control_zone("Z1")
        assert not [e for e in farm.db.recent_events(50) if e["kind"] == "decision"]
        farm.started_at -= 1100
        await farm.control_zone("Z1")
        assert len([e for e in farm.db.recent_events(50) if e["kind"] == "decision"]) == 1
    asyncio.run(scenario())


def test_a_restarted_node_whose_hello_was_lost_is_asked(farm):
    async def scenario():
        soil(farm, "N01", 50, BV="3.9")
        assert farm.fake.pings == []
        farm._on_node_restart("N01")                # perhaps it has another program now
        soil(farm, "N01", 50, BV="3.9")
        soil(farm, "N01", 50, BV="3.9")
        assert farm.fake.pings == [("N01", "PING")]
        farm._on_node_restart("N01")
        farm._hello_asked.clear()
        farm.on_frame(Frame("HELLO", "N01", 0, {"FW": "2", "CAP": "SOIL+BAT", "INT": "20"}), Line())
        soil(farm, "N01", 50, BV="3.9")
        assert len(farm.fake.pings) == 1
    asyncio.run(scenario())


def test_a_refused_pump_command_is_reported_once(farm):
    def alerts():
        return sum("refused" in e["message"] for e in farm.db.recent_events(50))

    async def scenario():
        water(farm)
        soil(farm, "N01", 5)
        soil(farm, "N02", 80)
        farm.fake.reject = "DRY"
        for _ in range(4):
            await farm.control_all()
            farm.zone_runtime("Z1").hold_until = 0
        assert len(farm.fake.commands()) == 4 and alerts() == 1
        farm.fake.reject = None
        await farm.control_all()             # it works again ...
        water(farm, p="0")                   # ... and later the tank runs empty once more
        farm.zone_runtime("Z1").lease_until = 0
        farm.fake.reject = "DRY"
        await farm.control_all()
        assert alerts() == 2

    asyncio.run(scenario())


def test_a_refused_or_unanswered_start_is_not_repeated_at_once(farm):
    """The repeated commands kept the radio busy, so the node's tank reports were lost."""
    async def scenario():
        water(farm)
        soil(farm, "N01", 5)
        soil(farm, "N02", 80)
        runtime = farm.zone_runtime("Z1")
        farm.fake.reject = "DRY"
        for _ in range(5):
            await farm.control_all()
        assert len(farm.fake.commands()) == 1
        assert 25 < runtime.hold_until - time.time() <= 30
        await farm.manual_pump("Z1", True, 5)       # a person does not have to wait
        assert len(farm.fake.commands()) == 2

        async def no_answer(node, ftype, fields):
            farm.fake.sent.append((node, ftype, dict(fields)))
            raise TimeoutError("W01 did not acknowledge CMD")
        farm.link.request = no_answer
        runtime.hold_until = 0
        for _ in range(5):
            await farm.control_all()
        assert len(farm.fake.commands()) == 3 and runtime.hold_until - time.time() <= 10

        runtime.hold_until, runtime.pump_on, runtime.lease_until = 0, True, 0
        for _ in range(2):
            await farm.control_all()                # a running pump is renewed without a pause ...
        assert len(farm.fake.commands()) == 5
        farm.db.update_zone("Z1", mode="manual")
        runtime.manual_until, runtime.hold_until = 0, time.time() + 30
        await farm.control_all()                    # ... and stopping never waits
        assert farm.fake.commands()[-1] == ("W01", {"PUMP": 0})

    asyncio.run(scenario())
