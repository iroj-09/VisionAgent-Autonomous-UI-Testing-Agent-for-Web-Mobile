from __future__ import annotations

import argparse
import asyncio
import sys

from dotenv import load_dotenv

from .agent import Agent
from .drivers import create_driver
from .safety import SafetyPolicy


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    p = argparse.ArgumentParser(prog="visionagent", description="Autonomous UI-testing agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run a test goal from the terminal")
    r.add_argument("goal")
    r.add_argument("--target", choices=["web", "android", "mock"], default="web")
    r.add_argument("--url", help="start URL (web)")
    r.add_argument("--serial", help="adb device serial (android)")
    r.add_argument("--package", help="app package to launch (android)")
    r.add_argument("--allow-domain", action="append", default=[], help="repeatable; default = start URL's domain")
    r.add_argument("--max-steps", type=int, default=40)
    r.add_argument("--headed", action="store_true", help="show the browser window")

    s = sub.add_parser("serve", help="start the web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)

    a = p.parse_args(argv)
    if a.cmd == "serve":
        import uvicorn
        uvicorn.run("visionagent.server:app", host=a.host, port=a.port)
        return

    domains = list(a.allow_domain)
    if a.target == "web" and a.url and not domains:
        from urllib.parse import urlparse
        domains = [urlparse(a.url).hostname or ""]
    driver = create_driver(a.target, url=a.url, serial=a.serial, package=a.package, headless=not a.headed)
    policy = SafetyPolicy.from_options(domains=domains, max_steps=a.max_steps)

    async def emit(ev: dict) -> None:
        if ev["type"] == "action":
            flag = "ok " if ev["allowed"] else "BLOCKED"
            print(f"[{flag}] {ev['name']} {ev['args']} {ev['reason']}")
        elif ev["type"] == "thought":
            print(f"  model: {ev['text'].strip()}")
        elif ev["type"] == "error":
            print(ev["message"], file=sys.stderr)

    res = asyncio.run(Agent(driver, policy, a.goal, a.target, emit=emit).run())
    print(f"\n{'PASS' if res.success else 'FAIL'} in {res.steps} steps: {res.summary}")
    for i in res.issues:
        print(f"  issue [{i['severity']}]: {i['description']}")
    sys.exit(0 if res.success else 1)
