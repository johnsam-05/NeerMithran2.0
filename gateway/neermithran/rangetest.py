"""Range test with a phone: where was the node when each packet was heard?

The person walking with the field node runs the NeerMithran Range app on
their phone. The app sends the phone's GPS position every few seconds; the
gateway logs every packet it hears from the node, and matches each one to
the phone's position at that moment, so each packet gets a distance from the
receiver.

The phone is far from the laptop during a walk, so it reaches the gateway
over the internet through a cloudflared "quick tunnel" (no account needed).
The tunnel points at a small separate web server that serves only the range
endpoints below and checks a one-time token, never the dashboard.

1. ``/rangetest`` in Telegram opens the tunnel and replies with a link.
2. The app opens the link, and Start (pressed next to the receiver) sets
   the receiver's location and starts a session.
3. Every 10 s Telegram gets the link state, distance and signal; the app
   shows the same live and vibrates when packets stop.
4. Stop (in the app, or ``/rangestop``) ends the session, sends a summary
   and closes the tunnel. The dashboard keeps every session for export.
"""

from __future__ import annotations

import asyncio
import bisect
import contextlib
import logging
import math
import re
import secrets
import shutil
import time
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from .service import Gateway

log = logging.getLogger(__name__)

RANGE_PORT = 8765
TICK_S = 10                  # Telegram update period during a session
HEARD_S = 3                  # a GPS point counts as 'heard' if a packet arrived within this many seconds
MATCH_S = 10                 # a packet takes the phone's position from a fix at most this far away in time
MAX_SESSION_S = 3 * 3600
IDLE_STOP_S = 15 * 60        # no GPS from the phone for this long ends the session
LINK_WAIT_S = 30 * 60        # an opened link with no Start closes after this
# Not api.trycloudflare.com: cloudflared names that one in its error messages.
TUNNEL_URL = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
EARTH_RADIUS_M = 6371008.8


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


class Fix(BaseModel):
    t: float = Field(description="phone time, ms since 1970 (GPS time)")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    acc: float | None = Field(None, ge=0, le=10000)


class StartBody(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    acc: float | None = Field(None, ge=0, le=10000)
    node: str | None = Field(None, max_length=16)


class FixesBody(BaseModel):
    fixes: list[Fix] = Field(max_length=2000)
    since: float | None = None   # ms; packets heard after this come back in the reply


class _QuietServer:
    """uvicorn server that leaves Ctrl+C to the main dashboard server."""

    def __init__(self, app: FastAPI, port: int) -> None:
        import uvicorn

        class Server(uvicorn.Server):
            @contextlib.contextmanager
            def capture_signals(self):  # type: ignore[override]
                yield

        self.server = Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.ensure_future(self.server.serve())

    async def stop(self) -> None:
        self.server.should_exit = True
        if self.task:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.task, 5)
        self.task = None


class RangeTest:
    def __init__(self, gateway: "Gateway", port: int = RANGE_PORT) -> None:
        self.gw = gateway
        self.db = gateway.db
        self.port = port
        self.token: str | None = None
        self.url: str | None = None
        self.chat_id: int | None = None
        self.opened_at = 0.0
        self.session_id: int | None = None
        self.node = "N01"
        self.home: tuple[float, float] | None = None
        self.started = 0.0
        self.fixes: list[tuple[float, float, float, float | None]] = []    # ts (s), lat, lon, acc
        self.packets: list[list[Any]] = []                                 # [ts, seq, dbm]
        self.app = self._build_app()
        self._server: _QuietServer | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._drain: asyncio.Task | None = None
        self._ticker: asyncio.Task | None = None
        self._lost_since: float | None = None

    # ---- state ------------------------------------------------------------------
    @property
    def active(self) -> bool:
        return self.session_id is not None

    def interval(self) -> float:
        return self.gw._report_interval(self.node) or 5.0

    # ---- link to the phone ------------------------------------------------------
    async def open(self, chat_id: int | None) -> str:
        """Start the phone server and the tunnel; return a message with the app link."""
        if self.url and self.token:
            self.chat_id = chat_id or self.chat_id
            return self._link_text()
        if shutil.which("cloudflared") is None:
            return "cloudflared is not installed on the gateway computer, so the phone cannot reach it."
        if self._server is None:
            self._server = _QuietServer(self.app, self.port)
            self._server.start()
        try:
            self.url = await self._start_tunnel()
        except Exception as exc:  # noqa: BLE001 - report any tunnel failure to the user
            log.warning("range test: tunnel failed: %s", exc)
            await self._close_link()
            return f"Could not open the internet link for the app: {exc}"
        self.token = secrets.token_urlsafe(12)
        self.chat_id = chat_id
        self.opened_at = time.time()
        if self._ticker is None:
            self._ticker = asyncio.ensure_future(self._tick_loop())
        return self._link_text()

    def link(self) -> str | None:
        return f"{self.url}/?t={self.token}" if self.url and self.token else None

    def _link_text(self) -> str:
        return (
            "📍 Range test link (valid until you stop the test):\n\n"
            f"{self.link()}\n\n"
            "1. Long-press the link and copy it.\n"
            "2. Open the NeerMithran Range app: it picks up the copied link.\n"
            "3. Stand next to the receiver and press Start.\n"
            "4. Walk. You get an update here every 10 s.\n"
            "Stop in the app, or send /rangestop."
        )

    async def _start_tunnel(self) -> str:
        self._proc = await asyncio.create_subprocess_exec(
            "cloudflared", "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{self.port}",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        assert self._proc.stdout is not None
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                line = await asyncio.wait_for(self._proc.stdout.readline(), deadline - time.monotonic())
            except asyncio.TimeoutError:
                break
            if not line:
                raise RuntimeError("cloudflared stopped")
            text = line.decode(errors="replace")
            if "failed to request quick Tunnel" in text:
                raise RuntimeError(
                    "this internet connection cannot reach Cloudflare. "
                    "Connect the laptop to another network (such as a phone hotspot) and send /rangetest again."
                )
            match = TUNNEL_URL.search(text)
            if match:
                self._drain = asyncio.ensure_future(self._drain_output())
                return match.group(0)
        raise RuntimeError("no tunnel address from cloudflared within 45 s")

    async def _drain_output(self) -> None:
        """Keep reading cloudflared's output so its pipe never fills up."""
        assert self._proc and self._proc.stdout
        while await self._proc.stdout.readline():
            pass

    async def _close_link(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._proc.wait(), 5)
        self._proc = None
        if self._drain:
            self._drain.cancel()
            self._drain = None
        if self._server:
            await self._server.stop()
            self._server = None
        self.url = None
        self.token = None

    # ---- session ------------------------------------------------------------------
    def start(self, lat: float, lon: float, acc: float | None, node: str | None = None) -> dict:
        if self.active:
            self._finish()
        self.node = node or self.node
        self.home = (lat, lon)
        self.started = time.time()
        self.fixes, self.packets = [], []
        self._lost_since = None
        self.session_id = self.db.create_range_session(self.node, lat, lon, acc)
        self.gw.event("info", "range", f"Range test started for {self.node}", self.node)
        return self.status()

    def add_fixes(self, fixes: list[Fix]) -> None:
        if not self.active:
            return
        rows = [(f.t / 1000.0, f.lat, f.lon, f.acc) for f in fixes]
        rows.sort()
        self.db.add_range_fixes(self.session_id, rows)
        for row in rows:
            bisect.insort(self.fixes, row)

    def on_frame(self, node_id: str, seq: int | None) -> None:
        if self.active and node_id == self.node:
            ts = time.time()
            self.packets.append([ts, seq, None])
            self.db.add_range_packet(self.session_id, ts, seq, None)

    def on_rssi(self, node_id: str, dbm: int) -> None:
        if self.active and node_id == self.node and self.packets:
            packet = self.packets[-1]
            if packet[2] is None and time.time() - packet[0] < 2:
                packet[2] = dbm
                self.db.set_range_packet_dbm(self.session_id, packet[0], dbm)

    async def stop(self, by: str = "") -> str:
        summary = self.summary_text() if self.active else "No range test is running."
        if self.active:
            self._finish()
            if by:
                summary += f"\nStopped by {by}."
        await self._close_link()
        if self._ticker:
            self._ticker.cancel()
            self._ticker = None
        return summary

    def _finish(self) -> None:
        self.db.end_range_session(self.session_id)
        self.gw.event("info", "range", f"Range test for {self.node} ended", self.node)
        self.session_id = None

    # ---- matching packets to positions --------------------------------------------
    def _fix_at(self, ts: float) -> tuple[float, float, float, float | None] | None:
        if not self.fixes:
            return None
        i = bisect.bisect_left(self.fixes, (ts,))
        best = min((self.fixes[j] for j in (i - 1, i) if 0 <= j < len(self.fixes)), key=lambda f: abs(f[0] - ts))
        return best if abs(best[0] - ts) <= MATCH_S else None

    def _dist(self, fix) -> float | None:
        if fix is None or self.home is None:
            return None
        return distance_m(self.home[0], self.home[1], fix[1], fix[2])

    def farthest_heard(self) -> float | None:
        best = None
        for ts, _, _ in self.packets:
            d = self._dist(self._fix_at(ts))
            if d is not None and (best is None or d > best):
                best = d
        return best

    def status(self, since_ms: float | None = None) -> dict:
        now = time.time()
        interval = self.interval()
        last = self.packets[-1] if self.packets else None
        age = now - last[0] if last else None
        if not self.active:
            link = "stopped"
        elif last is None:
            link = "waiting"
        elif age <= 3 * interval:
            link = "up"
        elif any(now - p[0] <= TICK_S for p in self.packets[-3:]):
            link = "weak"
        else:
            link = "lost"
        fix = self.fixes[-1] if self.fixes else None
        since = (since_ms or 0) / 1000.0
        recent = [{"t": round(p[0] * 1000), "dbm": p[2]} for p in self.packets if p[0] > since][-200:]
        dbms = [p[2] for p in self.packets if p[2] is not None]
        return {
            "active": self.active,
            "session": self.session_id,
            "node": self.node,
            "home": {"lat": self.home[0], "lon": self.home[1]} if self.home else None,
            "link": link,
            "last_packet_age_s": round(age, 1) if age is not None else None,
            "last_dbm": last[2] if last else None,
            "distance_m": _round(self._dist(fix)),
            "gps_age_s": round(now - fix[0], 1) if fix else None,
            "gps_acc_m": fix[3] if fix else None,
            "packets": len(self.packets),
            "expected": int((now - self.started) / interval) if self.active else None,
            "farthest_heard_m": _round(self.farthest_heard()),
            "weakest_dbm": min(dbms) if dbms else None,
            "recent": recent,
            "server_time": round(now * 1000),
        }

    # ---- Telegram -------------------------------------------------------------------
    def tick_text(self) -> str:
        s = self.status()
        now = time.time()
        clock = time.strftime("%H:%M:%S", time.localtime(now))
        icon = {"up": "✅ link UP", "weak": "⚠️ link WEAK", "lost": "❌ link LOST", "waiting": "⏳ waiting for packets"}[s["link"]]
        window = [p for p in self.packets if now - p[0] <= TICK_S]
        lines = [f"📡 {clock} {self.node}: {icon}"]
        if s["distance_m"] is not None:
            far = f" (farthest heard {s['farthest_heard_m']:.0f} m)" if s["farthest_heard_m"] is not None else ""
            lines.append(f"Distance: {s['distance_m']:.0f} m{far}")
        else:
            lines.append("Distance: waiting for the phone's GPS")
        window_dbm = [p[2] for p in window if p[2] is not None]
        if window_dbm:
            lines.append(f"Signal: {window_dbm[-1]} dBm")
        lines.append(f"Packets in the last {TICK_S} s: {len(window)} of ~{round(TICK_S / self.interval())} · total {s['packets']}")
        if self.packets:
            heard = time.strftime("%H:%M:%S", time.localtime(self.packets[-1][0]))
            lines.append(f"Last packet: {heard} ({s['last_packet_age_s']:.0f} s ago)")
        if s["gps_age_s"] is not None and s["gps_age_s"] > 30:
            lines.append(f"⚠️ No GPS from the phone for {s['gps_age_s']:.0f} s")
        return "\n".join(lines)

    def summary_text(self) -> str:
        s = self.status()
        minutes = (time.time() - self.started) / 60
        far = f"{s['farthest_heard_m']:.0f} m" if s["farthest_heard_m"] is not None else "unknown (no GPS)"
        weakest = f"{s['weakest_dbm']} dBm" if s["weakest_dbm"] is not None else "not recorded"
        return (
            f"🏁 Range test {s['session']} for {self.node} finished after {minutes:.0f} min\n"
            f"Farthest point a packet was heard: {far}\n"
            f"Weakest signal heard: {weakest}\n"
            f"Packets heard: {s['packets']} of ~{s['expected']}\n"
            "Every point is saved: dashboard → Network → Range tests (CSV)."
        )

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            try:
                await self._tick()
            except Exception:  # noqa: BLE001 - keep ticking
                log.exception("range test tick failed")

    async def _tick(self) -> None:
        now = time.time()
        if not self.active:
            if self.url and now - self.opened_at > LINK_WAIT_S:
                await self._send(await self.stop() + "\nThe link closed because no test was started.")
            return
        last_fix = self.fixes[-1][0] if self.fixes else self.started
        if now - self.started > MAX_SESSION_S or now - max(last_fix, self.started) > IDLE_STOP_S:
            await self._send(await self.stop("the time limit"))
            return
        await self._send(self.tick_text())

    async def _send(self, text: str) -> None:
        bot = self.gw.telegram
        chats = [self.chat_id] if self.chat_id else [c["chat_id"] for c in self.db.list_chats()]
        for chat in chats:
            await bot.send(chat, text)

    # ---- the phone's web server -------------------------------------------------------
    def _check(self, token: str | None) -> None:
        if not self.token or not token or not secrets.compare_digest(token, self.token):
            raise HTTPException(401, "This link has expired. Send /rangetest to the bot for a new one.")

    def _build_app(self) -> FastAPI:
        app = FastAPI(title="NeerMithran range test", docs_url=None, redoc_url=None, openapi_url=None)

        @app.get("/")
        async def root():
            return {"app": "NeerMithran range test", "hint": "Open this link in the NeerMithran Range app."}

        @app.get("/range/hello")
        async def hello(t: str | None = Query(None), x_range_token: str | None = Header(None)):
            self._check(x_range_token or t)
            return {"ok": True, "node": self.node, "interval_s": self.interval(), **self.status()}

        @app.post("/range/start")
        async def start(body: StartBody, x_range_token: str | None = Header(None)):
            self._check(x_range_token)
            status = self.start(body.lat, body.lon, body.acc, body.node)
            accuracy = f" (GPS ±{body.acc:.0f} m)" if body.acc is not None else ""
            await self._send(f"▶️ Range test {self.session_id} started for {self.node}. "
                             f"Receiver location set{accuracy}. Start walking.")
            return status

        @app.post("/range/fixes")
        async def fixes(body: FixesBody, x_range_token: str | None = Header(None)):
            self._check(x_range_token)
            self.add_fixes(body.fixes)
            return self.status(body.since)

        @app.get("/range/status")
        async def status(since: float | None = None, x_range_token: str | None = Header(None)):
            self._check(x_range_token)
            return self.status(since)

        @app.post("/range/stop")
        async def stop(x_range_token: str | None = Header(None)):
            self._check(x_range_token)
            text = self.summary_text() if self.active else "No range test was running."
            # Reply first, then close the tunnel this request came through.
            asyncio.get_running_loop().call_later(1, lambda: asyncio.ensure_future(self._stop_from_app()))
            return {"summary": text}

        return app

    async def _stop_from_app(self) -> None:
        await self._send(await self.stop("the app"))

    # ---- export ------------------------------------------------------------------------
    def session_points(self, session_id: int) -> dict | None:
        session = self.db.range_session(session_id)
        if session is None:
            return None
        fixes = self.db.range_fixes(session_id)
        packets = self.db.range_packets(session_id)
        keep = (self.home, self.fixes)
        self.home, self.fixes = (session["home_lat"], session["home_lon"]), fixes
        try:
            points = []
            for ts, seq, dbm in packets:
                fix = self._fix_at(ts)
                points.append({
                    "ts": ts, "seq": seq, "dbm": dbm,
                    "lat": fix[1] if fix else None, "lon": fix[2] if fix else None,
                    "gps_acc_m": fix[3] if fix else None,
                    "distance_m": _round(self._dist(fix)),
                })
            heard_at = [p[0] for p in packets]
            track = [{"ts": f[0], "lat": f[1], "lon": f[2], "acc": f[3],
                      "distance_m": _round(self._dist(f)),
                      "heard": _near(heard_at, f[0], HEARD_S)}
                     for f in fixes]
        finally:
            self.home, self.fixes = keep
        return {"session": session, "packets": points, "track": track}


def _near(sorted_times: list[float], ts: float, within: float) -> bool:
    i = bisect.bisect_left(sorted_times, ts - within)
    return i < len(sorted_times) and sorted_times[i] <= ts + within


def _round(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None
