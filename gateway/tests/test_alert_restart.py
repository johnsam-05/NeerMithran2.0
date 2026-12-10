"""A gateway restart must not repeat a zone warning the user already got."""

import asyncio

from neermithran.config import Config
from neermithran.service import Gateway


def make(tmp_path):
    return Gateway(Config(host="127.0.0.1", port=0, data_dir=tmp_path, dashboard_dir=tmp_path / "x",
                          weather_refresh_s=3600, control_interval_s=1))


def warnings(gw):
    return [e for e in gw.db.recent_events(50) if e["kind"] == "decision" and "No pump node" in e["message"]]


def test_no_repeat_warning_after_restart(tmp_path):
    gw = make(tmp_path)
    gw._seed_defaults()
    zone_id = gw.db.list_zones()[0]["id"]
    gw.db.create_node("N01")
    gw.db.update_node("N01", registered=1, zone_id=zone_id, capabilities="SOIL+PUMP")
    asyncio.run(gw.control_zone(zone_id))
    asyncio.run(gw.control_zone(zone_id))
    assert len(warnings(gw)) == 1
    gw.db.close()

    again = make(tmp_path)          # same database, like a restart
    asyncio.run(again.control_zone(zone_id))
    assert len(warnings(again)) == 1
    again.db.close()
