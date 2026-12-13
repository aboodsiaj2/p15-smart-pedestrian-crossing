"""FastAPI application for the local P15 telemetry dashboard."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.monitor import TelemetryMonitor
from backend.config import ROOT, load_config
from backend.storage import EventStore

CONFIG = load_config()
DATA = CONFIG.data_dir
store = EventStore(DATA / "crosswalk_events.db", DATA / "crosswalk_events.csv")
queues: set[asyncio.Queue] = set()
loop: asyncio.AbstractEventLoop | None = None


def _notify(_snapshot=None):
    if loop and queues:
        snapshot = monitor.snapshot()
        def publish():
            for queue in tuple(queues):
                if queue.full():
                    try: queue.get_nowait()
                    except asyncio.QueueEmpty: pass
                queue.put_nowait(snapshot)
        loop.call_soon_threadsafe(publish)


monitor = TelemetryMonitor(store, port=CONFIG.serial_port, baud_rate=CONFIG.baud_rate,
                           heartbeat_ms=CONFIG.heartbeat_ms, aliases=CONFIG.field_aliases, on_update=_notify)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global loop
    loop = asyncio.get_running_loop()
    monitor.start()
    yield
    monitor.stop()
    loop = None


app = FastAPI(title="P15 Smart Pedestrian Crossing", version="1.0.0", lifespan=lifespan)


class Settings(BaseModel):
    port: str | None = None
    baud_rate: int = Field(default=9600, ge=300, le=1_000_000)
    mode: str = "live"


@app.get("/api/status")
def get_status(): return monitor.snapshot()


@app.get("/api/ports")
def get_ports(): return {"ports": monitor.discover_ports(), "selected": monitor.port}


@app.get("/api/events")
def get_events(limit: int = 200, event_type: str | None = None):
    return {"events": store.list_events(limit, event_type)}


@app.get("/api/export.csv")
def export_csv():
    return FileResponse(store.csv_path, media_type="text/csv", filename="p15-crosswalk-events.csv")


@app.post("/api/settings")
def update_settings(settings: Settings):
    if settings.mode not in {"live", "simulation"}: raise HTTPException(400, "mode must be live or simulation")
    if settings.baud_rate not in {9600, 115200}: raise HTTPException(400, "baud_rate must be 9600 or 115200")
    monitor.configure(port=settings.port, baud_rate=settings.baud_rate, mode=settings.mode)
    return monitor.snapshot()


@app.post("/api/simulate/frame")
def simulate_frame(payload: dict):
    monitor.mode = "simulation"
    accepted = monitor.ingest_line(json.dumps(payload))
    if not accepted: raise HTTPException(422, "Frame did not pass telemetry validation")
    return monitor.snapshot()


@app.post("/api/simulate/fixture")
def simulate_fixture():
    try: return monitor.play_fixture(str(ROOT / "data" / "test_payloads.jsonl"), delay_ms=180)
    except FileNotFoundError: raise HTTPException(404, "Fixture file data/test_payloads.jsonl was not found")


@app.post("/api/simulate/scenario")
def simulate_scenario(): return monitor.run_scenario()


@app.post("/api/events/rotate")
def rotate_events(): return {"deleted": store.rotate(), "message": "Session log rotated."}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    queue: asyncio.Queue = asyncio.Queue(maxsize=1)
    queues.add(queue)
    try:
        await websocket.send_json(monitor.snapshot())
        while True: await websocket.send_json(await queue.get())
    except WebSocketDisconnect: pass
    finally: queues.discard(queue)


dist = ROOT / "frontend" / "dist"
if dist.exists():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    @app.get("/{path:path}")
    def frontend(path: str):
        candidate = (dist / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(dist.resolve()): return FileResponse(candidate)
        return FileResponse(dist / "index.html")
