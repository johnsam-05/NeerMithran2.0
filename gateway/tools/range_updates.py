"""Send a node's link status to the linked Telegram chats every few minutes.

For range walks: the person carrying the node gets "link up / lost" on their
phone without asking. Runs beside the gateway (reads its database read-only and
uses the bot token saved in Settings) and stops by itself after --hours.

    .venv/Scripts/python.exe tools/range_updates.py --node N01 --every 2 --hours 3
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path

import httpx

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "neermithran.db"


def signal_label(dbm: float) -> str:
    """Rough words for a LoRa RSSI at 2.4 kbps (the E220 still decodes near -120 dBm)."""
    if dbm >= -80:
        return "very strong"
    if dbm >= -100:
        return "good"
    if dbm >= -115:
        return "fair"
    return "weak, near the edge"


def signal_text(con: sqlite3.Connection, node: str, since: float) -> str | None:
    try:
        rows = [r[0] for r in con.execute(
            "SELECT dbm FROM rssi WHERE node_id = ? AND ts >= ? ORDER BY ts", (node, since))]
    except sqlite3.OperationalError:  # database from before signal strength was recorded
        return None
    if not rows:
        return None
    avg = sum(rows) / len(rows)
    return f"Signal: {rows[-1]} dBm (avg {avg:.0f}, {signal_label(avg)})"


def status_text(con: sqlite3.Connection, node: str, every_s: float, started: float) -> str:
    now = time.time()
    interval = con.execute("SELECT report_interval_s FROM nodes WHERE id = ?", (node,)).fetchone()
    interval = (interval and interval[0]) or 5
    got = con.execute("SELECT COUNT(*) FROM readings WHERE node_id = ? AND ts >= ?", (node, now - every_s)).fetchone()[0]
    last = con.execute("SELECT ts, soil_pct FROM readings WHERE node_id = ? ORDER BY ts DESC LIMIT 1", (node,)).fetchone()
    total = con.execute("SELECT COUNT(*) FROM readings WHERE node_id = ? AND ts >= ?", (node, started)).fetchone()[0]
    expected = round(every_s / interval)
    window = f"{every_s:g} s" if every_s < 60 else f"{every_s / 60:g} min"
    clock = time.strftime("%H:%M:%S", time.localtime(now))
    if last is None:
        return f"📡 {clock} {node}: nothing received yet."
    ago = now - last[0]
    heard = time.strftime("%H:%M:%S", time.localtime(last[0]))
    if ago <= 3 * interval:
        state = "✅ link UP"
    elif got:
        state = "⚠️ link WEAK"
    else:
        state = "❌ link LOST"
    signal = signal_text(con, node, now - every_s)
    return (f"📡 {clock} {node}: {state}\n"
            f"Packets in the last {window}: {got} of ~{expected}\n"
            + (f"{signal}\n" if signal else "")
            + f"Last packet: {heard} ({ago:.0f} s ago)\n"
            f"Total since start: {total}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--node", default="N01")
    parser.add_argument("--every", type=float, default=2, help="minutes between messages (0.5 = every 30 s)")
    parser.add_argument("--hours", type=float, default=3, help="stop after this many hours")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()

    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    settings = json.loads(con.execute("SELECT value FROM settings WHERE key = 'telegram'").fetchone()[0])
    token = settings.get("token")
    chats = [r[0] for r in con.execute("SELECT chat_id FROM telegram_chats WHERE alerts = 1")]
    if not token or not chats:
        raise SystemExit("no bot token or no linked chat with alerts on")
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    started = time.time()
    every_s = args.every * 60
    print(f"sending {args.node} status to {len(chats)} chat(s) every {args.every:g} min for {args.hours:g} h", flush=True)
    while time.time() - started < args.hours * 3600:
        text = status_text(con, args.node, every_s, started)
        for chat in chats:
            try:
                httpx.post(url, json={"chat_id": chat, "text": text}, timeout=20)
            except httpx.HTTPError as exc:
                print("send failed:", type(exc).__name__, flush=True)  # never print the URL: it holds the token
        print(text.replace("\n", " | "), flush=True)
        time.sleep(every_s)
    for chat in chats:
        try:
            httpx.post(url, json={"chat_id": chat, "text": f"📡 Range updates for {args.node} finished."}, timeout=20)
        except httpx.HTTPError:
            pass


if __name__ == "__main__":
    main()
