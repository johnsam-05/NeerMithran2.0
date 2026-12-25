"""One command to test two nodes that send together over LoRa.

Stop the gateway first (only one program can use the receiver), switch both
nodes on, wait a minute, then from the ``gateway`` folder:

    .venv/Scripts/python.exe tools/two_node_test.py

It finds the receiver by itself, lets both nodes report every 20 s for 10
minutes and counts what arrives. Then it sends settings to each node alone and
to both at the same moment. No pump is ever switched. At the end it gives the
nodes their old report time back, says PASS or FAIL, and saves the result in
``data/two-node-test/``.

    --nodes N02 W01     another pair
    --minutes 30        a longer test
    --port COM8         skip the search for the receiver
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from neermithran import protocol  # noqa: E402
from neermithran.link import CommandRejected, LinkManager, SerialTransport, available_ports  # noqa: E402

RESULTS = Path(__file__).resolve().parents[2] / "data" / "two-node-test"
WAIT_FOR_NODES_S = 150       # a sleeping node speaks only once a minute or less
MIN_DELIVERY_PCT = 90.0      # two nodes that choose their own moment do collide sometimes
MAX_MISSED_IN_A_ROW = 3
SLEEP_FROM_S = 60


def verdict(nodes: dict[str, dict], commands: dict[str, dict]) -> list[str]:
    """What is not good enough, in plain words. Empty = passed."""
    problems = []
    for name, n in nodes.items():
        if n["received"] == 0:
            problems.append(f"{name} was not heard at all")
            continue
        if n["delivery_pct"] < MIN_DELIVERY_PCT:
            problems.append(f"{name}: only {n['delivery_pct']:.0f}% of the messages arrived (needed: {MIN_DELIVERY_PCT:.0f}%)")
        if n["missed_in_a_row"] > MAX_MISSED_IN_A_ROW:
            problems.append(f"{name}: {n['missed_in_a_row']} messages lost in a row")
        if n["restarts"]:
            problems.append(f"{name} restarted {n['restarts']} time(s): check its power and wires")
    for what, c in commands.items():
        if c["ok"] < c["sent"]:
            problems.append(f"commands, {what}: {c['ok']} of {c['sent']} were answered")
    return problems


class Counter:
    """Counts the messages of one node by their running number."""

    def __init__(self) -> None:
        self.received = self.missed = self.missed_in_a_row = self.restarts = 0
        self.last: int | None = None
        self.times: list[float] = []

    def add(self, seq: int, now: float) -> None:
        if self.last is not None:
            gap = (seq - self.last) & 0xFFFF
            if gap == 0:
                return
            if gap > 1000:
                self.restarts += 1
            else:
                self.missed += gap - 1
                self.missed_in_a_row = max(self.missed_in_a_row, gap - 1)
        self.last = seq
        self.received += 1
        self.times.append(now)

    def result(self, rssi: list[int]) -> dict:
        total = self.received + self.missed
        gaps = [b - a for a, b in zip(self.times, self.times[1:])]
        return {"received": self.received, "missed": self.missed,
                "delivery_pct": round(self.received / total * 100, 1) if total else 0.0,
                "missed_in_a_row": self.missed_in_a_row, "restarts": self.restarts,
                "longest_gap_s": round(max(gaps), 1) if gaps else None,
                "signal_dbm": round(statistics.mean(rssi)) if rssi else None}


async def find_receiver(loop: asyncio.AbstractEventLoop) -> str:
    """Opening a port restarts the Nano; the receiver then says who it is."""
    ports = [p["device"] for p in available_ports()]
    if not ports:
        sys.exit("No USB device found. Plug in the receiver and try again.")
    busy = []
    for port in ports:
        said: list[str] = []
        transport = SerialTransport(port)
        transport.start(loop, lambda _t, line: said.append(line))
        end = time.monotonic() + 6
        while time.monotonic() < end and not any("LoRa receiver" in s or "# RSSI" in s for s in said):
            await asyncio.sleep(0.1)
        error = transport.last_error
        await asyncio.to_thread(transport.stop)
        if any("LoRa receiver" in s or "# RSSI" in s for s in said):
            return port
        if error:
            busy.append(f"{port}: {error}")
    sys.exit("The receiver was not found. Is the gateway still running? Stop it first.\n  " + "\n  ".join(busy))


async def run(port: str | None, names: list[str], minutes: float, interval: int, rounds: int) -> dict:
    port = port or await find_receiver(asyncio.get_running_loop())
    print(f"Receiver: {port}")
    details: dict[str, dict] = {}
    counters = {n: Counter() for n in names}
    rssi: dict[str, list[int]] = {n: [] for n in names}
    counting = False

    def on_frame(frame, _transport) -> None:
        if frame.type == protocol.HELLO and frame.node in names:
            details[frame.node] = {"interval": frame.get_int("INT"), "caps": frame.fields.get("CAP", "").split("+"),
                                   "firmware": frame.fields.get("FW")}
        if counting and frame.node in counters:
            counters[frame.node].add(frame.seq, time.monotonic())

    link = LinkManager(on_frame)
    link.interval_for = lambda n: details.get(n, {}).get("interval")
    link.sleeps = lambda n: "SLP" in details.get(n, {}).get("caps", []) and (link.interval_for(n) or 0) >= SLEEP_FROM_S
    link.on_rssi = lambda n, dbm: rssi[n].append(dbm) if counting and n in rssi else None
    link.attach(SerialTransport(port))

    async def ask(name: str) -> None:
        """Its first message (HELLO) may be missed: ask right after a report."""
        while name not in details:
            heard = link.last_heard.get(name, 0)
            if time.monotonic() - heard < 0.5:
                link.send(name, protocol.PING)
                await asyncio.sleep(3)
            await asyncio.sleep(0.05)

    async def set_interval(name: str, seconds: int) -> bool:
        try:
            await link.request(name, protocol.CFG, {"INT": seconds})
        except (TimeoutError, CommandRejected, ConnectionError):
            return False
        return True

    old: dict[str, int] = {}
    try:
        print(f"Waiting for {' and '.join(names)} (up to {WAIT_FOR_NODES_S} s) ...")
        await asyncio.wait([asyncio.ensure_future(ask(n)) for n in names], timeout=WAIT_FOR_NODES_S)
        silent = [n for n in names if n not in link.last_heard]
        unknown = [n for n in names if n not in details and n not in silent]
        for n in names:
            if n in details:
                print(f"  {n}: found, program {details[n]['firmware']}")
        if silent or unknown:
            problems = [f"{n} was not heard: check its power, its antenna and M0/M1" for n in silent]
            problems += [f"{n} is heard but does not answer: check the wire from D5 to the radio's RXD" for n in unknown]
            return {"port": port, "nodes": {}, "commands": {}, "problems": problems}

        for n in names:
            old[n] = details[n]["interval"]
            if old[n] != interval and await set_interval(n, interval):
                details[n]["interval"] = interval
        print(f"Both report every {interval} s. Counting for {minutes:g} minutes ...")
        counting = True
        begin = time.monotonic()
        while (left := begin + minutes * 60 - time.monotonic()) > 0:
            await asyncio.sleep(min(60, left))
            print(f"  {(time.monotonic() - begin) / 60:4.1f} min  " +
                  "   ".join(f"{n}: {c.received} arrived, {c.missed} lost" for n, c in counters.items()))
        counting = False
        nodes = {n: counters[n].result(rssi[n]) for n in names}

        print("Sending settings to each node, then to both at the same moment ...")
        commands = {}
        for n in names:
            ok = [await set_interval(n, interval) for _ in range(rounds)]
            commands[f"to {n} alone"] = {"sent": rounds, "ok": sum(ok)}
        both = []
        for _ in range(rounds):
            both += await asyncio.gather(*(set_interval(n, interval) for n in names))
        commands["to both together"] = {"sent": len(both), "ok": sum(both)}
        return {"port": port, "nodes": nodes, "commands": commands, "problems": verdict(nodes, commands)}
    finally:
        for n, seconds in old.items():
            if seconds != interval and not await set_interval(n, seconds):
                print(f"NOTE: {n} still reports every {interval} s. Set {seconds} s on the dashboard's node page.")
        link.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", help="the receiver's port; found by itself when left out")
    parser.add_argument("--nodes", nargs=2, default=["N01", "N02"])
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--interval", type=int, default=20, help="report time during the test (s)")
    parser.add_argument("--rounds", type=int, default=5, help="commands per node")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.ERROR)
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    result = asyncio.run(run(args.port, args.nodes, args.minutes, args.interval, args.rounds))

    print("\nRESULT")
    for name, n in result["nodes"].items():
        print(f"  {name}: {n['received']} arrived, {n['missed']} lost = {n['delivery_pct']}%   "
              f"longest gap {n['longest_gap_s']} s   signal {n['signal_dbm']} dBm")
    for what, c in result["commands"].items():
        print(f"  Commands {what}: {c['ok']} of {c['sent']} answered")
    print("\nPASS: both nodes work together." if not result["problems"] else "\nFAIL:")
    for p in result["problems"]:
        print("  -", p)
    if not args.no_save:
        RESULTS.mkdir(parents=True, exist_ok=True)
        path = RESULTS / f"{started.replace(':', '').replace(' ', '-')}.json"
        path.write_text(json.dumps({"started": started, "simulated": result["port"].startswith("socket://"),
                                    "minutes": args.minutes, "interval_s": args.interval, **result}, indent=2),
                        encoding="utf-8")
        print(f"\nSaved in {path}")
    sys.exit(1 if result["problems"] else 0)


if __name__ == "__main__":
    main()
