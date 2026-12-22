"""SQLite storage. All access happens on the asyncio event-loop thread."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS zones (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    crop           TEXT NOT NULL DEFAULT 'general',
    base_override  REAL,
    mode           TEXT NOT NULL DEFAULT 'auto',
    created_at     REAL NOT NULL,
    pump_node_id   TEXT,
    pump_ch        INTEGER NOT NULL DEFAULT 1,
    monitor_only   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS nodes (
    id                TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    zone_id           TEXT REFERENCES zones(id) ON DELETE SET NULL,
    registered        INTEGER NOT NULL DEFAULT 0,
    simulated         INTEGER NOT NULL DEFAULT 0,
    capabilities      TEXT NOT NULL DEFAULT '',
    firmware          TEXT,
    report_interval_s INTEGER,
    node_dry_cm       INTEGER,
    soil_dry_raw      INTEGER NOT NULL DEFAULT 1023,
    soil_wet_raw      INTEGER NOT NULL DEFAULT 300,
    tank_height_cm    REAL,
    tank_offset_cm    REAL NOT NULL DEFAULT 0,
    tank_min_pct      REAL NOT NULL DEFAULT 10,
    first_seen        REAL NOT NULL,
    last_seen         REAL
);

CREATE TABLE IF NOT EXISTS readings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id      TEXT NOT NULL,
    ts           REAL NOT NULL,
    soil_raw     INTEGER,
    soil_pct     REAL,
    temperature  REAL,
    humidity     REAL,
    distance_cm  REAL,
    tank_pct     REAL,
    pump         INTEGER,
    faults       INTEGER NOT NULL DEFAULT 0,
    pump2        INTEGER,
    battery_v    REAL,
    battery_pct  REAL
);
CREATE INDEX IF NOT EXISTS idx_readings_node_ts ON readings(node_id, ts);

CREATE TABLE IF NOT EXISTS events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       REAL NOT NULL,
    level    TEXT NOT NULL,
    kind     TEXT NOT NULL,
    node_id  TEXT,
    zone_id  TEXT,
    message  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);

-- Signal strength of each packet heard over LoRa, as the receiver reports it.
CREATE TABLE IF NOT EXISTS rssi (
    node_id  TEXT NOT NULL,
    ts       REAL NOT NULL,
    dbm      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rssi_node_ts ON rssi(node_id, ts);

-- Every forecast we download is kept: it is training data for the offline
-- prediction model planned for phase 3.
CREATE TABLE IF NOT EXISTS forecasts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fetched_at  REAL NOT NULL,
    latitude    REAL NOT NULL,
    longitude   REAL NOT NULL,
    payload     TEXT NOT NULL
);

-- Daily observed weather (Open-Meteo archive) for the farm's location:
-- used for the water-savings report and to train the offline forecast model.
CREATE TABLE IF NOT EXISTS weather_history (
    latitude    REAL NOT NULL,
    longitude   REAL NOT NULL,
    date        TEXT NOT NULL,
    data        TEXT NOT NULL,
    PRIMARY KEY (latitude, longitude, date)
);

CREATE TABLE IF NOT EXISTS users (
    username       TEXT PRIMARY KEY,
    password_hash  TEXT NOT NULL,
    role           TEXT NOT NULL DEFAULT 'user',
    display_name   TEXT,
    prefs          TEXT,
    created_at     REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT PRIMARY KEY,
    username    TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    created_at  REAL NOT NULL,
    expires_at  REAL NOT NULL
);

-- Telegram chats linked to a dashboard account (removed with the account).
CREATE TABLE IF NOT EXISTS telegram_chats (
    chat_id    INTEGER PRIMARY KEY,
    username   TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    name       TEXT,
    alerts     INTEGER NOT NULL DEFAULT 1,
    linked_at  REAL NOT NULL
);
-- Range tests: a phone walks away from the receiver and reports its GPS
-- position; every packet the gateway hears is matched to where the phone was.
CREATE TABLE IF NOT EXISTS range_sessions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id   TEXT NOT NULL,
    started   REAL NOT NULL,
    stopped   REAL,
    home_lat  REAL NOT NULL,
    home_lon  REAL NOT NULL,
    home_acc  REAL
);
CREATE TABLE IF NOT EXISTS range_fixes (
    session_id  INTEGER NOT NULL,
    ts          REAL NOT NULL,
    lat         REAL NOT NULL,
    lon         REAL NOT NULL,
    acc         REAL
);
CREATE INDEX IF NOT EXISTS idx_range_fixes ON range_fixes(session_id, ts);
CREATE TABLE IF NOT EXISTS range_packets (
    session_id  INTEGER NOT NULL,
    ts          REAL NOT NULL,
    seq         INTEGER,
    dbm         INTEGER
);
CREATE INDEX IF NOT EXISTS idx_range_packets ON range_packets(session_id, ts);
"""

# Columns added after the first release: a database made by an older version
# gets them when it is opened (CREATE TABLE IF NOT EXISTS does not add columns).
ADDED_COLUMNS = {
    "zones": {
        "pump_node_id": "TEXT",
        "pump_ch": "INTEGER NOT NULL DEFAULT 1",
        "monitor_only": "INTEGER NOT NULL DEFAULT 0",
    },
    "readings": {"pump2": "INTEGER", "battery_v": "REAL", "battery_pct": "REAL"},
}

NODE_FIELDS = {
    "name",
    "zone_id",
    "registered",
    "simulated",
    "capabilities",
    "firmware",
    "report_interval_s",
    "node_dry_cm",
    "soil_dry_raw",
    "soil_wet_raw",
    "tank_height_cm",
    "tank_offset_cm",
    "tank_min_pct",
    "last_seen",
}
ZONE_FIELDS = {"name", "crop", "base_override", "mode", "pump_node_id", "pump_ch", "monitor_only"}


class Database:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self._add_missing_columns()
        self.conn.commit()

    def _add_missing_columns(self) -> None:
        for table, columns in ADDED_COLUMNS.items():
            present = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}
            for name, definition in columns.items():
                if name not in present:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    def close(self) -> None:
        self.conn.close()

    # ---- settings -------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )
        self.conn.commit()

    # ---- zones ------------------------------------------------------------
    def list_zones(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM zones ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def get_zone(self, zone_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM zones WHERE id=?", (zone_id,)).fetchone()
        return dict(row) if row else None

    def create_zone(self, zone_id: str, name: str, crop: str = "general") -> dict:
        self.conn.execute(
            "INSERT OR IGNORE INTO zones(id, name, crop, created_at) VALUES(?, ?, ?, ?)",
            (zone_id, name, crop, time.time()),
        )
        self.conn.commit()
        return self.get_zone(zone_id)  # type: ignore[return-value]

    def update_zone(self, zone_id: str, **changes: Any) -> dict | None:
        self._update("zones", ZONE_FIELDS, zone_id, changes)
        return self.get_zone(zone_id)

    def delete_zone(self, zone_id: str) -> None:
        self.conn.execute("DELETE FROM zones WHERE id=?", (zone_id,))
        self.conn.commit()

    # ---- nodes ------------------------------------------------------------
    def list_nodes(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM nodes ORDER BY simulated, id").fetchall()
        return [dict(r) for r in rows]

    def get_node(self, node_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        return dict(row) if row else None

    def create_node(self, node_id: str, simulated: bool = False) -> dict:
        self.conn.execute(
            "INSERT OR IGNORE INTO nodes(id, name, simulated, first_seen) VALUES(?, ?, ?, ?)",
            (node_id, node_id, int(simulated), time.time()),
        )
        self.conn.commit()
        return self.get_node(node_id)  # type: ignore[return-value]

    def update_node(self, node_id: str, **changes: Any) -> dict | None:
        self._update("nodes", NODE_FIELDS, node_id, changes)
        return self.get_node(node_id)

    def delete_node(self, node_id: str) -> None:
        self.conn.execute("DELETE FROM readings WHERE node_id=?", (node_id,))
        self.conn.execute("UPDATE zones SET pump_node_id=NULL, pump_ch=1 WHERE pump_node_id=?", (node_id,))
        self.conn.execute("DELETE FROM nodes WHERE id=?", (node_id,))
        self.conn.commit()

    # ---- readings ---------------------------------------------------------
    def add_reading(self, reading: dict) -> dict:
        cols = ", ".join(reading)
        marks = ", ".join("?" for _ in reading)
        cur = self.conn.execute(
            f"INSERT INTO readings({cols}) VALUES({marks})", tuple(reading.values())
        )
        self.conn.commit()
        return {"id": cur.lastrowid, **reading}

    def latest_reading(self, node_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM readings WHERE node_id=? ORDER BY ts DESC LIMIT 1", (node_id,)
        ).fetchone()
        return dict(row) if row else None

    def readings_since(self, node_id: str, since: float, max_points: int = 400) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM readings WHERE node_id=? AND ts>=? ORDER BY ts", (node_id, since)
        ).fetchall()
        rows = [dict(r) for r in rows]
        if len(rows) <= max_points:
            return rows
        step = len(rows) / max_points
        return [rows[int(i * step)] for i in range(max_points)] + [rows[-1]]

    # ---- signal strength ----------------------------------------------------
    def add_rssi(self, node_id: str, dbm: int) -> None:
        self.conn.execute("INSERT INTO rssi(node_id, ts, dbm) VALUES(?,?,?)", (node_id, time.time(), dbm))
        self.conn.commit()

    # ---- range tests --------------------------------------------------------
    def create_range_session(self, node_id: str, lat: float, lon: float, acc: float | None) -> int:
        cur = self.conn.execute(
            "INSERT INTO range_sessions(node_id, started, home_lat, home_lon, home_acc) VALUES(?,?,?,?,?)",
            (node_id, time.time(), lat, lon, acc),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def end_range_session(self, session_id: int) -> None:
        self.conn.execute("UPDATE range_sessions SET stopped=? WHERE id=? AND stopped IS NULL", (time.time(), session_id))
        self.conn.commit()

    def add_range_fixes(self, session_id: int, fixes: list[tuple[float, float, float, float | None]]) -> None:
        self.conn.executemany(
            "INSERT INTO range_fixes(session_id, ts, lat, lon, acc) VALUES(?,?,?,?,?)",
            [(session_id, *f) for f in fixes],
        )
        self.conn.commit()

    def add_range_packet(self, session_id: int, ts: float, seq: int | None, dbm: int | None) -> None:
        self.conn.execute(
            "INSERT INTO range_packets(session_id, ts, seq, dbm) VALUES(?,?,?,?)", (session_id, ts, seq, dbm)
        )
        self.conn.commit()

    def set_range_packet_dbm(self, session_id: int, ts: float, dbm: int) -> None:
        self.conn.execute("UPDATE range_packets SET dbm=? WHERE session_id=? AND ts=?", (dbm, session_id, ts))
        self.conn.commit()

    def range_sessions(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM range_packets p WHERE p.session_id=s.id) AS packets, "
            "(SELECT COUNT(*) FROM range_fixes f WHERE f.session_id=s.id) AS fixes "
            "FROM range_sessions s ORDER BY s.started DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def range_session(self, session_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM range_sessions WHERE id=?", (session_id,)).fetchone()
        return dict(row) if row else None

    def range_fixes(self, session_id: int) -> list[tuple[float, float, float, float | None]]:
        return [tuple(r) for r in self.conn.execute(
            "SELECT ts, lat, lon, acc FROM range_fixes WHERE session_id=? ORDER BY ts", (session_id,))]

    def range_packets(self, session_id: int) -> list[tuple[float, int | None, int | None]]:
        return [tuple(r) for r in self.conn.execute(
            "SELECT ts, seq, dbm FROM range_packets WHERE session_id=? ORDER BY ts", (session_id,))]

    # ---- events -----------------------------------------------------------
    def add_event(
        self,
        level: str,
        kind: str,
        message: str,
        node_id: str | None = None,
        zone_id: str | None = None,
    ) -> dict:
        ts = time.time()
        cur = self.conn.execute(
            "INSERT INTO events(ts, level, kind, node_id, zone_id, message) VALUES(?,?,?,?,?,?)",
            (ts, level, kind, node_id, zone_id, message),
        )
        self.conn.commit()
        return {
            "id": cur.lastrowid,
            "ts": ts,
            "level": level,
            "kind": kind,
            "node_id": node_id,
            "zone_id": zone_id,
            "message": message,
        }

    def recent_events(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM events ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ---- forecasts --------------------------------------------------------
    def add_forecast(self, latitude: float, longitude: float, payload: dict) -> None:
        self.conn.execute(
            "INSERT INTO forecasts(fetched_at, latitude, longitude, payload) VALUES(?,?,?,?)",
            (time.time(), latitude, longitude, json.dumps(payload)),
        )
        self.conn.commit()

    def latest_forecast(self, latitude: float, longitude: float) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM forecasts WHERE abs(latitude-?)<0.01 AND abs(longitude-?)<0.01 "
            "ORDER BY fetched_at DESC LIMIT 1",
            (latitude, longitude),
        ).fetchone()
        if not row:
            return None
        return {"fetched_at": row["fetched_at"], "payload": json.loads(row["payload"])}

    # ---- telegram chats -------------------------------------------------------
    def link_chat(self, chat_id: int, username: str, name: str = "") -> dict:
        self.conn.execute(
            "INSERT INTO telegram_chats(chat_id, username, name, alerts, linked_at) VALUES(?, ?, ?, 1, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET username=excluded.username, name=excluded.name, "
            "linked_at=excluded.linked_at",
            (chat_id, username, name[:60], time.time()),
        )
        self.conn.commit()
        return self.get_chat(chat_id)  # type: ignore[return-value]

    def get_chat(self, chat_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM telegram_chats WHERE chat_id=?", (chat_id,)).fetchone()
        return dict(row) if row else None

    def list_chats(self, username: str | None = None) -> list[dict]:
        if username is None:
            rows = self.conn.execute("SELECT * FROM telegram_chats ORDER BY linked_at").fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM telegram_chats WHERE username=? ORDER BY linked_at", (username,)
            ).fetchall()
        return [dict(r) for r in rows]

    def set_chat_alerts(self, chat_id: int, on: bool) -> None:
        self.conn.execute("UPDATE telegram_chats SET alerts=? WHERE chat_id=?", (int(on), chat_id))
        self.conn.commit()

    def unlink_chat(self, chat_id: int) -> None:
        self.conn.execute("DELETE FROM telegram_chats WHERE chat_id=?", (chat_id,))
        self.conn.commit()

    # ---- weather history --------------------------------------------------
    @staticmethod
    def _grid(value: float) -> float:
        return round(float(value), 2)

    def save_history(self, latitude: float, longitude: float, days: list[dict]) -> int:
        lat, lon = self._grid(latitude), self._grid(longitude)
        self.conn.executemany(
            "INSERT INTO weather_history(latitude, longitude, date, data) VALUES(?, ?, ?, ?) "
            "ON CONFLICT(latitude, longitude, date) DO UPDATE SET data=excluded.data",
            [(lat, lon, d["date"], json.dumps(d)) for d in days],
        )
        self.conn.commit()
        return len(days)

    def load_history(self, latitude: float, longitude: float) -> list[dict]:
        rows = self.conn.execute(
            "SELECT data FROM weather_history WHERE latitude=? AND longitude=? ORDER BY date",
            (self._grid(latitude), self._grid(longitude)),
        ).fetchall()
        return [json.loads(r["data"]) for r in rows]

    def history_range(self, latitude: float, longitude: float) -> tuple[str | None, str | None, int]:
        row = self.conn.execute(
            "SELECT MIN(date) AS first, MAX(date) AS last, COUNT(*) AS n FROM weather_history "
            "WHERE latitude=? AND longitude=?",
            (self._grid(latitude), self._grid(longitude)),
        ).fetchone()
        return row["first"], row["last"], row["n"]

    def _update(self, table: str, allowed: set[str], key: str, changes: dict) -> None:
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}")
        if not changes:
            return
        assignments = ", ".join(f"{col}=?" for col in changes)
        self.conn.execute(
            f"UPDATE {table} SET {assignments} WHERE id=?", (*changes.values(), key)
        )
        self.conn.commit()
