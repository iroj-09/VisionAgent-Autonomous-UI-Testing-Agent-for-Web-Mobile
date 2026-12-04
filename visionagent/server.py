"""Web UI backend: start/stop runs, stream live frames + events over WebSocket."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent import Agent, to_jpeg_b64
from .drivers import create_driver
from .safety import DEFAULT_ALLOWED_ACTIONS, SafetyPolicy

STATIC = Path(__file__).parent / "static"


class RunRequest(BaseModel):
    target: str = "web"                # web | android | mock
    goal: str
    url: str | None = None
    serial: str | None = None
    package: str | None = None
    allowed_domains: list[str] = []
    allowed_actions: list[str] | None = None
    max_steps: int = 40
    headless: bool = True


class Hub:
    """Fan-out of agent events to all connected browsers + current-run state."""

    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.agent: Agent | None = None
        self.task: asyncio.Task | None = None
        self.mirror_task: asyncio.Task | None = None
        self.last_frame: dict | None = None

    async def broadcast(self, ev: dict) -> None:
        if ev.get("type") == "frame":
            self.last_frame = ev
        for ws in list(self.clients):
            try:
                await ws.send_json(ev)
            except Exception:
                self.clients.discard(ws)

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


def create_app(session_factory=None, runs_dir="runs") -> FastAPI:
    app = FastAPI(title="VisionAgent")
    hub = Hub()
    app.state.hub = hub

    async def mirror(agent: Agent):
        """Live device mirroring: ~2 fps while a run is active, independent of the agent steps."""
        while True:
            await asyncio.sleep(0.5)
            try:
                png = await agent.driver.screenshot()
                await hub.broadcast({"type": "frame", "image": to_jpeg_b64(png)})
            except Exception:
                pass  # driver not started yet / already stopped

    async def run_agent(agent: Agent):
        hub.mirror_task = asyncio.create_task(mirror(agent))
        try:
            await agent.run()
        finally:
            hub.mirror_task.cancel()

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/config")
    async def config():
        return {"targets": ["web", "android", "mock"], "actions": sorted(DEFAULT_ALLOWED_ACTIONS)}

    @app.post("/api/run")
    async def start_run(req: RunRequest):
        if hub.running:
            raise HTTPException(409, "a run is already in progress")
        try:
            driver = create_driver(req.target, url=req.url, serial=req.serial,
                                   package=req.package, headless=req.headless)
        except ValueError as e:
            raise HTTPException(400, str(e))
        domains = list(req.allowed_domains)
        if req.target == "web" and req.url and not domains:
            from urllib.parse import urlparse
            host = urlparse(req.url).hostname
            domains = [host] if host else []   # default: stay on the start domain
        policy = SafetyPolicy.from_options(actions=req.allowed_actions, domains=domains,
                                           max_steps=req.max_steps)
        agent = Agent(driver, policy, req.goal, req.target, session_factory=session_factory,
                      emit=hub.broadcast, runs_dir=runs_dir)
        hub.agent = agent
        hub.task = asyncio.create_task(run_agent(agent))
        return {"status": "started"}

    @app.post("/api/stop")
    async def stop_run():
        if hub.agent and hub.running:
            hub.agent.stop()
        return {"status": "stopping"}

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        hub.clients.add(socket)
        await socket.send_json({"type": "status", "state": "running" if hub.running else "idle"})
        if hub.last_frame:
            await socket.send_json(hub.last_frame)
        try:
            while True:
                await socket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(socket)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
