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
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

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


def create_app(gateway: Gateway) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await gateway.start()
        yield
        await gateway.stop()

    app = FastAPI(title="NeerMithran Gateway", lifespan=lifespan)

    def not_found(what: str):
        raise HTTPException(404, f"{what} not found")

    # ---- overview ---------------------------------------------------------------
    @app.get("/api/status")
    async def status():
        return gateway.status()

    @app.get("/api/overview")
    async def overview():
        return {
            "status": gateway.status(),
            "weather": gateway.weather.snapshot(),
            "zones": gateway.zone_list(),
            "nodes": gateway.nodes(),
            "events": gateway.db.recent_events(50),
            "crops": CROPS,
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
        columns = ["time", "soil_raw", "soil_pct", "temperature", "humidity", "distance_cm", "tank_pct", "pump", "faults"]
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
    async def update_zone(zone_id: str, body: ZoneUpdate):
        changes = body.model_dump(exclude_unset=True)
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
    async def pump(zone_id: str, body: PumpRequest):
        zone = await gateway.manual_pump(zone_id, body.on, body.minutes)
        return zone or not_found("zone")

    @app.get("/api/crops")
    async def crops():
        return CROPS

    # ---- weather & settings -----------------------------------------------------
    @app.get("/api/weather")
    async def weather():
        return gateway.weather.snapshot()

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

    # ---- live updates -----------------------------------------------------------
    @app.websocket("/ws")
    async def live(ws: WebSocket):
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
