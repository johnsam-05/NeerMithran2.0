"""HTTP + WebSocket API served to the dashboard."""

from __future__ import annotations

import asyncio
import csv
import io
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auth import ROLES, SESSION_COOKIE, SESSION_DAYS, AuthError, User, required_role
from . import lora
from .link import available_ports
from .service import Gateway
from .threshold import CROPS, base_for
from .weather import geocode


class NodeUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=40)
    zone_id: str | None = None
    registered: bool | None = None
    soil_dry_raw: int | None = Field(None, ge=0, le=1023)
    soil_wet_raw: int | None = Field(None, ge=0, le=1023)
    tank_height_cm: float | None = Field(None, gt=0, le=1000)
    tank_offset_cm: float | None = Field(None, ge=0, le=500)
    tank_min_pct: float | None = Field(None, ge=0, le=90)
    report_interval_s: int | None = Field(None, ge=2, le=3600)


class Calibrate(BaseModel):
    point: str = Field(pattern="^(dry|wet)$")


class ZoneCreate(BaseModel):
    id: str = Field(min_length=1, max_length=8, pattern="^[A-Za-z0-9-]+$")
    name: str = Field(min_length=1, max_length=40)
    crop: str = "general"


class ZoneUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=40)
    crop: str | None = None
    base_override: float | None = Field(None, ge=5, le=90)
    clear_base_override: bool = False
    mode: str | None = Field(None, pattern="^(auto|manual)$")
    pump_node_id: str | None = None          # None = the pump node placed in the zone
    pump_ch: int | None = Field(None, ge=1, le=2)
    monitor_only: bool | None = None


class PumpRequest(BaseModel):
    on: bool
    minutes: float = Field(5, gt=0, le=60)


class LocationUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class LinkUpdate(BaseModel):
    serial_port: str = ""
    simulator: bool = True


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class NewUser(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)
    display_name: str = Field("", max_length=40)
    role: str = "user"


class PasswordChange(BaseModel):
    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=1, max_length=200)


class PasswordReset(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class RoleChange(BaseModel):
    role: str


class TelegramUpdate(BaseModel):
    token: str | None = Field(None, max_length=100)
    enabled: bool | None = None
    ai_key: str | None = Field(None, max_length=300)
    ai_enabled: bool | None = None


class DemoUpdate(BaseModel):
    active: bool | None = None
    scenario: str | None = Field(None, max_length=20)
    temp_max: float | None = Field(None, ge=10, le=50)
    temp_min: float | None = Field(None, ge=0, le=40)
    humidity: float | None = Field(None, ge=5, le=100)
    rain_today: float | None = Field(None, ge=0, le=200)
    rain_tomorrow: float | None = Field(None, ge=0, le=200)
    rain_prob: float | None = Field(None, ge=0, le=100)
    rain_now: float | None = Field(None, ge=0, le=50)
    blackout: str | None = Field(None, pattern="^(off|cached|predicted|static)$")
    tank_pct: float | None = Field(None, ge=0, le=100)
    tank_real: bool | None = None
    node_down: bool | None = None
    speed: int | None = None
    soil: dict[str, float] | None = None


class Prefs(BaseModel):
    mode: str | None = Field(None, pattern="^(simple|advanced)$")
    lang: str | None = Field(None, pattern="^(en|ta)$")


def create_app(gateway: Gateway) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await gateway.start()
        yield
        await gateway.stop()

    app = FastAPI(title="NeerMithran Gateway", lifespan=lifespan)

    def not_found(what: str):
        raise HTTPException(404, f"{what} not found")

    auth = gateway.auth

    # ---- access control: every /api route goes through here --------------------
    @app.middleware("http")
    async def require_login(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        need = required_role(request.method, path)
        user = auth.session_user(request.cookies.get(SESSION_COOKIE))
        request.state.user = user
        if need is not None:
            if user is None:
                return JSONResponse({"detail": "Please log in."}, status_code=401)
            if need == "admin" and not user.is_admin:
                return JSONResponse({"detail": "Only an admin can do this."}, status_code=403)
        return await call_next(request)

    def current_user(request: Request) -> User:
        return request.state.user

    def set_session(response: Response, token: str) -> None:
        response.set_cookie(
            SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", path="/"
        )

    def auth_error(exc: AuthError):
        raise HTTPException(400, str(exc)) from exc

    # ---- accounts -----------------------------------------------------------------
    @app.get("/api/auth/status")
    async def auth_status(request: Request):
        user = request.state.user
        return {"setup_needed": not auth.has_users(), "user": user.public() if user else None}

    @app.post("/api/auth/setup")
    async def auth_setup(body: NewUser, response: Response):
        if auth.has_users():
            raise HTTPException(409, "Already set up. Log in instead.")
        try:
            user = auth.create_user(body.username, body.password, "admin", body.display_name)
        except AuthError as exc:
            auth_error(exc)
        set_session(response, auth.create_session(user.username))
        gateway.event("info", "settings", f"Admin account {user.username} created")
        return user.public()

    @app.post("/api/auth/login")
    async def auth_login(body: Login, response: Response):
        try:
            user, token = auth.login(body.username, body.password)
        except AuthError as exc:
            raise HTTPException(401, str(exc)) from exc
        set_session(response, token)
        return user.public()

    @app.post("/api/auth/logout", status_code=204)
    async def auth_logout(request: Request, response: Response):
        auth.logout(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")

    @app.put("/api/auth/password", status_code=204)
    async def change_password(body: PasswordChange, request: Request):
        user = current_user(request)
        try:
            auth.login(user.username, body.current)
        except AuthError as exc:
            raise HTTPException(400, "Current password is wrong.") from exc
        try:
            auth.set_password(user.username, body.new, keep_token=request.cookies.get(SESSION_COOKIE))
        except AuthError as exc:
            auth_error(exc)

    @app.put("/api/auth/prefs")
    async def set_prefs(body: Prefs, request: Request):
        changes = body.model_dump(exclude_none=True)
        return auth.set_prefs(current_user(request).username, changes).public()

    @app.get("/api/users")
    async def users():
        return [u.public() for u in auth.list_users()]

    @app.post("/api/users", status_code=201)
    async def create_user(body: NewUser):
        try:
            user = auth.create_user(body.username, body.password, body.role, body.display_name)
        except AuthError as exc:
            auth_error(exc)
        gateway.event("info", "settings", f"Account {user.username} ({user.role}) created")
        return user.public()

    @app.delete("/api/users/{username}", status_code=204)
    async def delete_user(username: str, request: Request):
        if username.lower() == current_user(request).username:
            raise HTTPException(400, "You can't delete your own account.")
        if not auth.get_user(username):
            not_found("user")
        try:
            auth.delete_user(username)
        except AuthError as exc:
            auth_error(exc)

    @app.put("/api/users/{username}/password", status_code=204)
    async def reset_password(username: str, body: PasswordReset):
        if not auth.get_user(username):
            not_found("user")
        try:
            auth.set_password(username.lower(), body.password)
        except AuthError as exc:
            auth_error(exc)

    @app.put("/api/users/{username}/role")
    async def change_role(username: str, body: RoleChange):
        if body.role not in ROLES:
            raise HTTPException(400, "unknown role")
        try:
            return auth.set_role(username, body.role).public()
        except AuthError as exc:
            auth_error(exc)

    # ---- overview ---------------------------------------------------------------
    @app.get("/api/status")
    async def status():
        return gateway.status()

    @app.get("/api/overview")
    async def overview():
        return {
            "status": gateway.status(),
            "weather": gateway.weather_snapshot(),
            "zones": gateway.zone_list(),
            "nodes": gateway.nodes(),
            "events": gateway.db.recent_events(50),
            "crops": CROPS,
            "demo": gateway.demo.view(),
        }

    # ---- nodes ------------------------------------------------------------------
    @app.get("/api/nodes")
    async def list_nodes():
        return gateway.nodes()

    @app.patch("/api/nodes/{node_id}")
    async def update_node(node_id: str, body: NodeUpdate):
        changes = body.model_dump(exclude_unset=True)
        if "zone_id" in changes and changes["zone_id"] and not gateway.db.get_zone(changes["zone_id"]):
            raise HTTPException(400, "unknown zone")
        node = gateway.update_node(node_id, changes)
        return node or not_found("node")

    @app.delete("/api/nodes/{node_id}", status_code=204)
    async def delete_node(node_id: str):
        if not gateway.db.get_node(node_id):
            not_found("node")
        gateway.delete_node(node_id)

    @app.post("/api/nodes/{node_id}/calibrate")
    async def calibrate(node_id: str, body: Calibrate):
        if not gateway.db.get_node(node_id):
            not_found("node")
        try:
            return gateway.calibrate_soil(node_id, body.point)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/nodes/{node_id}/ping", status_code=202)
    async def ping(node_id: str):
        try:
            await gateway.ping(node_id)
        except ConnectionError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/nodes/{node_id}/readings")
    async def readings(node_id: str, hours: float = Query(6, gt=0, le=24 * 31)):
        if not gateway.db.get_node(node_id):
            not_found("node")
        return gateway.db.readings_since(node_id, time.time() - hours * 3600)

    @app.get("/api/nodes/{node_id}/readings.csv")
    async def readings_csv(node_id: str, hours: float = Query(24, gt=0, le=24 * 365)):
        if not gateway.db.get_node(node_id):
            not_found("node")
        rows = gateway.db.readings_since(node_id, time.time() - hours * 3600, max_points=10**9)
        columns = ["time", "soil_raw", "soil_pct", "temperature", "humidity", "distance_cm", "tank_pct", "pump", "faults",
                   "pump2", "battery_v", "battery_pct"]
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(columns)
        for r in rows:
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"]))
            writer.writerow([stamp, *(r[c] for c in columns[1:])])
        filename = f"neermithran-{node_id}-{time.strftime('%Y%m%d-%H%M')}.csv"
        return PlainTextResponse(
            out.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ---- zones ------------------------------------------------------------------
    @app.get("/api/zones")
    async def zones():
        return gateway.zone_list()

    @app.post("/api/zones", status_code=201)
    async def create_zone(body: ZoneCreate):
        if body.crop not in CROPS:
            raise HTTPException(400, "unknown crop")
        zone_id = body.id.upper()
        if gateway.db.get_zone(zone_id):
            raise HTTPException(409, "zone already exists")
        return gateway.create_zone(zone_id, body.name, body.crop)

    @app.patch("/api/zones/{zone_id}")
    async def update_zone(zone_id: str, body: ZoneUpdate, request: Request):
        changes = body.model_dump(exclude_unset=True)
        if not current_user(request).is_admin and set(changes) - {"mode"}:
            raise HTTPException(403, "Only an admin can change zone settings.")
        if changes.pop("clear_base_override", False):
            changes["base_override"] = None
        try:
            zone = gateway.update_zone(zone_id, changes)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return zone or not_found("zone")

    @app.delete("/api/zones/{zone_id}", status_code=204)
    async def delete_zone(zone_id: str):
        if not gateway.db.get_zone(zone_id):
            not_found("zone")
        if gateway.zone_members(zone_id):
            raise HTTPException(409, "move or remove the zone's nodes first")
        gateway.delete_zone(zone_id)

    @app.post("/api/zones/{zone_id}/pump")
    async def pump(zone_id: str, body: PumpRequest, request: Request):
        user = current_user(request)
        try:
            zone = await gateway.manual_pump(zone_id, body.on, body.minutes, by=user.display_name if user else None)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return zone or not_found("zone")

    @app.get("/api/crops")
    async def crops():
        return CROPS

    # ---- weather & settings -----------------------------------------------------
    @app.get("/api/weather")
    async def weather():
        return gateway.weather_snapshot()

    @app.post("/api/weather/refresh")
    async def refresh_weather():
        return await gateway.refresh_weather()

    # ---- insights: weather history, offline model, water savings ---------------
    @app.get("/api/insights/status")
    async def insights_status():
        return gateway.insights.status()

    @app.post("/api/insights/update")
    async def insights_update():
        await gateway.insights.update(force=True)
        status = gateway.insights.status()
        if status["history"]["days"] == 0 and status["last_error"]:
            raise HTTPException(503, "Downloading weather history needs internet.")
        return status

    @app.get("/api/insights/water")
    async def water_report(
        zone: str = Query("Z1", max_length=8),
        months: int = Query(12, ge=1, le=72),
        acres: float = Query(1.0, gt=0, le=1000),
    ):
        z = gateway.db.get_zone(zone) or not_found("zone")
        base = base_for(z["crop"], z["base_override"])
        report = await asyncio.to_thread(gateway.insights.water_report, base, months, acres)
        if report is None:
            raise HTTPException(409, "No weather history yet. Connect to the internet once to download it.")
        return {**report, "zone": {"id": z["id"], "name": z["name"], "crop": z["crop"]}}

    @app.get("/api/geocode")
    async def search_place(q: str = Query(min_length=2, max_length=80)):
        try:
            return await geocode(q)
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Place search needs internet. Enter coordinates instead.") from exc

    @app.get("/api/settings")
    async def settings():
        return {"location": gateway.location(), "link": gateway.link_settings()}

    @app.put("/api/settings/location")
    async def set_location(body: LocationUpdate):
        return gateway.set_location(body.name, body.latitude, body.longitude)

    @app.put("/api/settings/link")
    async def set_link(body: LinkUpdate):
        if body.serial_port and not re.match(r"^[\w./\\-]+$", body.serial_port):
            raise HTTPException(400, "invalid serial port name")
        return gateway.set_link_settings(body.serial_port, body.simulator)

    @app.get("/api/serial-ports")
    async def serial_ports():
        return available_ports()

    @app.get("/api/events")
    async def events(limit: int = Query(100, ge=1, le=1000)):
        return gateway.db.recent_events(limit)

    @app.get("/api/link/log")
    async def link_log():
        return gateway.link.log_lines

    # ---- range tests (phone app) -------------------------------------------------
    @app.get("/api/range")
    async def range_overview():
        rt = gateway.rangetest
        return {"live": rt.status(), "link": rt.link(), "sessions": gateway.db.range_sessions()}

    @app.get("/api/range/{session_id}")
    async def range_session(session_id: int):
        points = gateway.rangetest.session_points(session_id)
        if points is None:
            not_found("range test")
        return points

    @app.get("/api/range/{session_id}/points.csv")
    async def range_csv(session_id: int):
        points = gateway.rangetest.session_points(session_id)
        if points is None:
            not_found("range test")
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["kind", "time", "seq", "dbm", "lat", "lon", "gps_acc_m", "distance_m", "heard"])
        stamp = lambda ts: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))  # noqa: E731
        for p in points["packets"]:
            writer.writerow(["packet", stamp(p["ts"]), p["seq"], p["dbm"], p["lat"], p["lon"],
                             p["gps_acc_m"], p["distance_m"], 1])
        for f in points["track"]:
            writer.writerow(["gps", stamp(f["ts"]), "", "", f["lat"], f["lon"], f["acc"], f["distance_m"],
                             int(f["heard"])])
        filename = f"neermithran-range-{session_id}.csv"
        return PlainTextResponse(
            out.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ---- network health & capacity planner ---------------------------------------
    @app.get("/api/network")
    async def network():
        return gateway.network()

    @app.post("/api/network/reset", status_code=204)
    async def network_reset():
        gateway.link.stats.reset()

    @app.get("/api/network/plan")
    async def network_plan(
        sf: int = Query(9, ge=7, le=11),
        bw: int = Query(125),
        cr: int = Query(1, ge=1, le=4),
        payload: int = Query(60, ge=5, le=255),
        interval: float = Query(300, ge=5, le=86400),
        nodes: int = Query(20, ge=1, le=5000),
    ):
        if bw not in lora.BANDWIDTHS_KHZ:
            raise HTTPException(400, "bandwidth must be 125, 250 or 500 kHz")
        return lora.plan(sf, bw, cr, payload, interval, nodes)

    # ---- demo mode ----------------------------------------------------------------
    @app.get("/api/demo")
    async def demo_state():
        return gateway.demo.view()

    @app.put("/api/demo")
    async def demo_update(body: DemoUpdate):
        try:
            return gateway.demo.update(body.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ---- telegram bot -------------------------------------------------------------
    bot = gateway.telegram

    @app.get("/api/telegram")
    async def telegram_settings():
        return bot.public_settings()

    @app.put("/api/telegram")
    async def telegram_update(body: TelegramUpdate):
        try:
            return await bot.configure(**body.model_dump())
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/telegram/me")
    async def telegram_me(request: Request):
        user = current_user(request)
        return {
            "enabled": bot.settings()["enabled"],
            "connected": bot.connected,
            "bot_username": bot.bot_username,
            "chats": [bot._chat_view(c) for c in gateway.db.list_chats(user.username)],
        }

    @app.post("/api/telegram/link-code")
    async def telegram_link_code(request: Request):
        if not bot.running:
            raise HTTPException(409, "The Telegram bot is not switched on. Ask the admin to set it up in Settings.")
        return bot.create_link_code(current_user(request).username)

    @app.delete("/api/telegram/chats/{chat_id}", status_code=204)
    async def telegram_unlink(chat_id: int, request: Request):
        user = current_user(request)
        chat = gateway.db.get_chat(chat_id) or not_found("chat")
        if chat["username"] != user.username and not user.is_admin:
            raise HTTPException(403, "That chat belongs to another account.")
        gateway.db.unlink_chat(chat_id)
        await bot.send(chat_id, "This chat was disconnected from the farm in the dashboard.")

    # ---- live updates -----------------------------------------------------------
    @app.websocket("/ws")
    async def live(ws: WebSocket):
        if auth.session_user(ws.cookies.get(SESSION_COOKIE)) is None:
            await ws.close(code=4401)
            return
        await gateway.hub.connect(ws)
        try:
            while True:
                await ws.receive_text()  # keep-alive pings from the browser
        except WebSocketDisconnect:
            pass
        finally:
            gateway.hub.disconnect(ws)

    _mount_dashboard(app, gateway.config.dashboard_dir)
    return app


def _mount_dashboard(app: FastAPI, dist: Path) -> None:
    """Serve the built React dashboard, with client-side routing fallback."""
    index = dist / "index.html"
    if not index.is_file():

        @app.get("/")
        def no_dashboard():
            return {
                "message": "Dashboard not built yet. Run `npm run build` in dashboard/, "
                "or use `npm run dev` during development."
            }

        return

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)
