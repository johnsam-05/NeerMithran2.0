"""The range walk messages show signal strength when the receiver reports it."""

import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import range_updates  # noqa: E402


def make_db(with_rssi=True):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE nodes(id TEXT, report_interval_s REAL)")
    con.execute("CREATE TABLE readings(node_id TEXT, ts REAL, soil_pct REAL)")
    con.execute("INSERT INTO nodes VALUES('N01', 5)")
    now = time.time()
    for i in range(6):
        con.execute("INSERT INTO readings VALUES('N01', ?, 40)", (now - 25 + i * 5,))
    if with_rssi:
        con.execute("CREATE TABLE rssi(node_id TEXT, ts REAL, dbm INTEGER)")
        for i, dbm in enumerate([-100, -104, -108]):
            con.execute("INSERT INTO rssi VALUES('N01', ?, ?)", (now - 10 + i * 5, dbm))
    return con, now


def test_signal_line_shows_last_and_average():
    con, now = make_db()
    text = range_updates.status_text(con, "N01", 30, now - 60)
    assert "link UP" in text
    assert "Signal: -108 dBm (avg -104, fair)" in text


def test_old_database_without_rssi_table_still_works():
    con, now = make_db(with_rssi=False)
    text = range_updates.status_text(con, "N01", 30, now - 60)
    assert "link UP" in text and "Signal" not in text


def test_signal_labels():
    assert range_updates.signal_label(-70) == "very strong"
    assert range_updates.signal_label(-95) == "good"
    assert range_updates.signal_label(-120) == "weak, near the edge"
