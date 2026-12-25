"""Full system test: the real gateway program against the virtual LoRa field.

Two soil nodes and a water node with two pumps, through the same serial code,
protocol, database and web API as in real use. It uses a temporary database
and its own ports, so a running gateway is not disturbed. Takes about 7 min.

    python tools/system_test.py
"""

from __future__ import annotations

import asyncio
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from neermithran.db import Database  # noqa: E402
from virtual_field import standard_field  # noqa: E402

HTTP, RADIO = 8021, 9121
ROOT = Path(__file__).resolve().parents[1]
results: list[tuple[bool, str, str]] = []
t0 = time.monotonic()


def check(name: str, ok: bool, detail: object = "") -> None:
    results.append((bool(ok), name, str(detail)))
    print(f"{time.monotonic() - t0:6.0f} s  {'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)


class Rig:
    def __init__(self, data_dir: str) -> None:
        self.data_dir = data_dir
        self.http = httpx.AsyncClient(base_url=f"http://127.0.0.1:{HTTP}", timeout=20)
        self.proc: subprocess.Popen | None = None

    async def start_gateway(self) -> None:
        env = {**os.environ, "NM_DATA_DIR": self.data_dir, "NM_PORT": str(HTTP), "NM_HOST": "127.0.0.1",
               "NM_SIMULATOR": "0", "NM_CONTROL_INTERVAL_S": "2"}
        self.log = open(Path(self.data_dir) / "gateway.txt", "ab")
        self.proc = subprocess.Popen([sys.executable, "-m", "neermithran"], cwd=ROOT, env=env, stdout=self.log, stderr=self.log)
        await self.until(self._up, 30)

    async def _up(self) -> bool:
        try:
            return (await self.http.get("/api/auth/status")).status_code == 200
        except httpx.HTTPError:
            return False

    def kill_gateway(self) -> None:
        # The whole process tree: on Windows a venv's python only starts the real one.
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True)
        else:
            self.proc.kill()
        self.proc.wait()
        self.log.close()

    async def until(self, predicate, timeout: float) -> float | None:
        """Seconds until the condition is true, or None."""
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            result = predicate()
            if asyncio.iscoroutine(result):
                result = await result
            if result:
                return max(0.1, round(time.monotonic() - start, 1))
            await asyncio.sleep(0.3)
        return None

    async def get(self, path: str):
        r = await self.http.get(path)
        r.raise_for_status()
        return r.json()

    async def patch(self, path: str, **body):
        r = await self.http.patch(path, json=body)
        r.raise_for_status()
        return r.json()

    async def node(self, node_id: str) -> dict:
        return next((n for n in await self.get("/api/nodes") if n["id"] == node_id), {})

    async def zone(self, zone_id: str) -> dict:
        return next(z for z in await self.get("/api/zones") if z["id"] == zone_id)

    async def events(self, text: str) -> int:
        return sum(text in e["message"] for e in (await self.get("/api/overview"))["events"])


async def watch_for_stalls() -> None:
    """The nodes live in this program: if the computer holds it up, they all fall silent."""
    last = time.monotonic()
    while True:
        await asyncio.sleep(0.2)
        now = time.monotonic()
        if now - last > 1.5:
            print(f"{now - t0:6.0f} s  NOTE  this test program stood still for {now - last:.1f} s", flush=True)
        last = now


async def run(rig: Rig) -> None:
    air, receiver, nodes = standard_field()
    n1, n2, w = nodes["N01"], nodes["N02"], nodes["W01"]
    await receiver.plug_in(RADIO)
    db = Database(Path(rig.data_dir) / "neermithran.db")     # the web page accepts only real port names
    db.set_setting("link", {"serial_port": f"socket://127.0.0.1:{RADIO}", "simulator": False})
    db.close()
    await rig.start_gateway()
    r = await rig.http.post("/api/auth/setup", json={"username": "tester", "password": secrets.token_hex(8)})
    r.raise_for_status()

    # ---- set-up ------------------------------------------------------------------
    n2.drop_next_hello = True                        # its first message gets lost
    for node in nodes.values():
        node.power_on()

    async def all_known():
        found = {n["id"]: n for n in await rig.get("/api/nodes")}
        return len(found) == 3 and all(n["capabilities"] and n["online"] for n in found.values())
    check("all three nodes are found, also the one whose HELLO was lost", (s := await rig.until(all_known, 60)), f"{s} s")

    await rig.http.post("/api/zones", json={"id": "Z2", "name": "Zone 2", "crop": "general"})
    await rig.patch("/api/nodes/N01", registered=True, zone_id="Z1", report_interval_s=5)
    await rig.patch("/api/nodes/N02", registered=True, zone_id="Z2", report_interval_s=5)
    await rig.patch("/api/nodes/W01", registered=True, zone_id="Z1", tank_height_cm=100, tank_min_pct=10)
    for z in ("Z1", "Z2"):
        await rig.patch(f"/api/zones/{z}", base_override=40, mode="auto")
    await rig.patch("/api/zones/Z2", pump_node_id="W01", pump_ch=2)
    s = await rig.until(lambda: n1.interval_s == n2.interval_s == 5 and w.dry_cm == 90, 40)
    check("new report times and the tank's dry limit reach the nodes", s, f"{s} s")

    # ---- watering ------------------------------------------------------------------
    n1.soil_pct, n2.soil_pct = 90, 5
    s = await rig.until(lambda: w.pump[1], 60)
    check("dry zone 2 starts pump 2", s, f"{s} s")
    check("pump 1 of the wet zone 1 stays off", not w.pump[0])
    n1.soil_pct = 5
    s = await rig.until(lambda: all(w.pump), 60)
    check("both pumps run when both zones are dry", s, f"{s} s")
    n2.soil_pct = 95
    s = await rig.until(lambda: not w.pump[1], 60)
    check("pump 2 stops when zone 2 is wet, pump 1 goes on", s and w.pump[0], f"{s} s")
    log_len = len(w.pump_log)
    await asyncio.sleep(70)
    check("pump 1 runs on past the 60 s limit of one command", w.pump[0] and len(w.pump_log) == log_len)

    # ---- gateway stops -------------------------------------------------------------
    rig.kill_gateway()
    s = await rig.until(lambda: not w.pump[0], 75)
    check("gateway stopped: the pump switches itself off within 60 s", s is not None and s <= 62, f"{s} s")
    await rig.start_gateway()
    s = await rig.until(lambda: w.pump[0], 60)
    check("gateway started again: nodes are back and zone 1 is watered", s, f"{s} s")
    warnings = await rig.events("No fresh soil") + await rig.events("No pump node")
    check("no false warnings after the restart", warnings == 0, f"{warnings} warnings")

    # ---- tank ------------------------------------------------------------------------
    w.distance_cm = 97.0
    s = await rig.until(lambda: not w.pump[0], 10)
    check("empty tank: the node stops the pump itself", s is not None, f"{s} s")

    async def blocked():
        z = await rig.zone("Z1")
        return z["decision"].get("level") == "critical" and not z["pump_on"]
    s = await rig.until(blocked, 60)
    await asyncio.sleep(10)
    check("empty tank: the gateway blocks watering", s and not any(w.pump), f"{s} s")
    w.distance_cm = None
    async def unknown():
        return "tank sensor" in (await rig.zone("Z1"))["decision"].get("reason", "")
    s = await rig.until(unknown, 90)
    check("failed tank sensor: no automatic watering", s and not any(w.pump), f"{s} s")
    w.distance_cm = 20.0
    s = await rig.until(lambda: w.pump[0], 90)
    check("tank is fine again: watering goes on", s, f"{s} s")

    # ---- water node restarts ---------------------------------------------------------
    w.power_off()
    w.drop_next_hello = True
    await asyncio.sleep(2)
    w.power_on()
    s = await rig.until(lambda: w.pump[0], 60)
    check("water node restarts: pump off, then watering goes on", s, f"{s} s")
    async def told():
        return await rig.events("W01 restarted") > 0
    s = await rig.until(told, 40)
    await asyncio.sleep(20)      # its next report must not show the same restart again
    check("its restart is reported once", s and await rig.events("W01 restarted") == 1, f"{s} s")

    # ---- lost node ---------------------------------------------------------------------
    n1.power_off()
    async def gone():
        return not (await rig.node("N01"))["online"]
    s = await rig.until(gone, 60)
    check("lost soil node is shown offline", s, f"{s} s")
    s = await rig.until(lambda: not w.pump[0], 60)
    check("no watering without a fresh soil reading", s is not None, f"{s} s")
    n1.soil_pct = 80
    n1.power_on()
    async def back():
        return (await rig.node("N01"))["online"]
    check("the node comes back by itself", (s := await rig.until(back, 40)), f"{s} s")

    # ---- battery -------------------------------------------------------------------------
    n2.battery_v = 3.45
    async def low():
        return await rig.events("battery low") > 0
    s = await rig.until(low, 60)
    await asyncio.sleep(12)
    check("low battery gives exactly one warning", s and await rig.events("battery low") == 1, f"{s} s")

    # ---- sleep -----------------------------------------------------------------------------
    await rig.patch("/api/nodes/N02", report_interval_s=60)
    s = await rig.until(lambda: n2.asleep, 90)
    check("report time of 60 s: the node goes to sleep", s, f"{s} s")
    offline_before = await rig.events("went offline")
    await rig.patch("/api/nodes/N02", report_interval_s=10)
    await asyncio.sleep(3)
    check("a setting for a sleeping node waits", n2.interval_s == 60 and n2.asleep)
    s = await rig.until(lambda: n2.interval_s == 10, 140)      # two reports: the first can meet another node's
    check("it arrives just after the node's next report that is heard", s, f"{s} s")
    check("the sleeping node was never called offline", await rig.events("went offline") == offline_before
          and (await rig.node("N02"))["online"])

    # ---- receiver unplugged -------------------------------------------------------------------
    await receiver.unplug()
    async def all_off():
        return not any(n["online"] for n in await rig.get("/api/nodes"))
    check("receiver unplugged: all nodes offline", (s := await rig.until(all_off, 15)), f"{s} s")
    await receiver.plug_in(RADIO)
    async def all_on():
        return all(n["online"] for n in await rig.get("/api/nodes"))
    check("receiver plugged in again: all nodes back", (s := await rig.until(all_on, 45)), f"{s} s")

    # ---- a weak radio link -----------------------------------------------------------------------
    air.loss = 0.3
    n2.soil_pct = 5
    s = await rig.until(lambda: w.pump[1], 90)
    check("watering starts although 3 of 10 messages get lost", s, f"{s} s")
    n2.soil_pct = 95
    s = await rig.until(lambda: not w.pump[1], 90)
    check("and stops again", s, f"{s} s")
    net = await rig.get("/api/network")
    print("\nmessages in the air", air.sent, " collisions", air.collisions)
    for n in net["nodes"]:
        print(f"  {n['node_id']}: {n['received']} received, {n['missed']} missed; commands {n['commands']}, "
              f"confirmed {n['confirmed']}, failed {n['failed']}, median {n['confirm_ms_median']} ms")
    if "--log" in sys.argv:
        print("\n".join(["", *air.trace, ""]))
    for node in nodes.values():
        node.power_off()


async def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data_dir:
        rig = Rig(data_dir)
        stalls = asyncio.ensure_future(watch_for_stalls())
        try:
            await run(rig)
        except Exception as exc:  # noqa: BLE001 - show what broke, then clean up
            check("the test ran to its end", False, repr(exc))
        finally:
            stalls.cancel()
            if rig.proc and rig.proc.poll() is None:
                rig.kill_gateway()
            log = (Path(data_dir) / "gateway.txt").read_text(errors="replace")
            errors = [l for l in log.splitlines() if "ERROR" in l or "Traceback" in l]
            check("no errors in the gateway's log", not errors, errors[:3])
            if "--log" in sys.argv:
                print(log)
            await rig.http.aclose()
    passed = sum(ok for ok, *_ in results)
    print(f"\n{passed} of {len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
