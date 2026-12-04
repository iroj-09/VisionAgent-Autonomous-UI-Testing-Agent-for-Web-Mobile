"""The core agent loop. Knows nothing about web vs. mobile: it only sees a
Driver (screenshots + primitive actions), a SafetyPolicy and a LiveSession."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

from PIL import Image

from .drivers.base import Driver
from .live import GeminiLive, LiveSession
from .safety import SafetyPolicy
from .tools import execute, specs_for

Emit = Callable[[dict], Awaitable[None]]

SYSTEM_PROMPT = """You are VisionAgent, an autonomous UI-testing agent. You see the app ONLY through screenshots
and act through the provided tools. After each action you receive a fresh screenshot.

Rules:
- Work toward the user's test goal step by step. Call exactly one action tool per turn.
- Coordinates are normalized 0-1000 (x right, y down). Aim at the center of the target element.
- To type, tap the input field first, then call type_text.
- If something looks broken (misaligned UI, errors, unresponsive control, wrong text), call report_issue.
- Never attempt actions outside the test goal. If a tool is rejected, choose another approach.
- When the goal is achieved or impossible, call done with success and a concise summary.
Target platform: {platform}. Test goal: {goal}"""


@dataclass
class RunResult:
    run_id: str
    goal: str
    target: str
    success: bool = False
    summary: str = ""
    steps: int = 0
    issues: list[dict] = field(default_factory=list)
    audit: list[dict] = field(default_factory=list)
    duration_s: float = 0.0


def to_jpeg_b64(png: bytes, max_w: int = 720, quality: int = 70) -> str:
    im = Image.open(io.BytesIO(png)).convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


SessionFactory = Callable[[str, list[dict]], LiveSession]


class Agent:
    def __init__(self, driver: Driver, policy: SafetyPolicy, goal: str, target: str,
                 session_factory: SessionFactory | None = None, emit: Emit | None = None,
                 runs_dir: str | Path | None = "runs", max_idle_turns: int = 2):
        self.driver, self.policy, self.goal, self.target = driver, policy, goal, target
        self.session_factory = session_factory or (lambda p, s: GeminiLive(p, s))
        self.emit = emit or self._noop
        self.runs_dir = Path(runs_dir) if runs_dir else None
        self.max_idle_turns = max_idle_turns
        self._stop = asyncio.Event()

    @staticmethod
    async def _noop(_: dict) -> None:
        pass

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> RunResult:
        t0 = time.monotonic()
        res = RunResult(uuid.uuid4().hex[:8], self.goal, self.target)
        out_dir = None
        if self.runs_dir:
            out_dir = self.runs_dir / res.run_id
            out_dir.mkdir(parents=True, exist_ok=True)
        specs = specs_for(self.policy.allowed_actions, self.driver.capabilities)
        prompt = SYSTEM_PROMPT.format(platform=self.driver.name, goal=self.goal)
        await self.emit({"type": "status", "state": "running", "run_id": res.run_id})
        try:
            async with self.driver:
                session = self.session_factory(prompt, specs)
                async with session:
                    await self._loop(session, res, out_dir)
        except Exception as e:  # surface infrastructure errors to the UI/report
            res.summary = f"Run aborted: {type(e).__name__}: {e}"
            await self.emit({"type": "error", "message": res.summary})
        res.audit = list(self.policy.audit)
        res.duration_s = round(time.monotonic() - t0, 2)
        if out_dir:
            (out_dir / "report.json").write_text(json.dumps(asdict(res), indent=2))
        await self.emit({"type": "result", **asdict(res)})
        await self.emit({"type": "status", "state": "idle"})
        return res

    async def _observe(self, session: LiveSession, note: str, out_dir, res: RunResult) -> None:
        png = await self.driver.screenshot()
        if out_dir:
            (out_dir / f"step_{res.steps:03d}.png").write_bytes(png)
        await self.emit({"type": "frame", "image": to_jpeg_b64(png)})
        await session.send_observation(png, note)

    async def _loop(self, session: LiveSession, res: RunResult, out_dir) -> None:
        note = "Initial screen. Begin the test."
        idle = 0
        finished = False
        while not finished and not self._stop.is_set():
            await self._observe(session, note, out_dir, res)
            acted = False
            note = "Screen after your last action."
            async for ev in session.receive_turn():
                if ev.text:
                    await self.emit({"type": "thought", "text": ev.text})
                if ev.tool_call is None:
                    continue
                acted = True
                call = ev.tool_call
                result, finished = await self._handle(call.name, call.args, res)
                await session.send_tool_result(call, result)
                if finished or self._stop.is_set():
                    break
            if finished:
                break
            idle = 0 if acted else idle + 1
            if idle >= self.max_idle_turns:
                res.summary = res.summary or "Model stopped issuing actions."
                break
            if not acted:
                note = "You must call a tool. Choose an action or call done."
        if self._stop.is_set() and not res.summary:
            res.summary = "Stopped by user."

    async def _handle(self, name: str, args: dict, res: RunResult) -> tuple[dict, bool]:
        decision = self.policy.check(name, args, self.driver.capabilities)
        await self.emit({"type": "action", "name": name, "args": args,
                         "allowed": decision.allowed, "reason": decision.reason})
        if not decision.allowed:
            fatal = "budget" in decision.reason
            if fatal:
                res.summary = f"Stopped: {decision.reason}"
            return {"error": f"BLOCKED by safety policy: {decision.reason}"}, fatal

        if name == "done":
            res.success = bool(args.get("success"))
            res.summary = str(args.get("summary", ""))
            return {"result": "ok"}, True
        if name == "report_issue":
            res.issues.append({"description": args.get("description", ""),
                               "severity": args.get("severity", "medium"), "step": res.steps})
            return {"result": "recorded"}, False

        try:
            msg = await execute(self.driver, name, args)
        except Exception as e:
            return {"error": f"{type(e).__name__}: {e}"}, False
        res.steps += 1
        loc = await self.driver.location()
        post = self.policy.location_ok(loc, self.target)
        if not post.allowed:
            res.summary = f"Stopped: {post.reason}"
            self.policy.audit.append({"action": "location_check", "allowed": False, "reason": post.reason})
            await self.emit({"type": "action", "name": "location_check", "args": {"url": loc},
                             "allowed": False, "reason": post.reason})
            return {"error": post.reason}, True
        return {"result": msg}, False
