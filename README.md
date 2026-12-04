# VisionAgent

Autonomous UI-testing agent for **web and mobile** apps, built on the **Gemini Live API**.
It looks at live screenshots and acts through `tap` / `type_text` / `scroll` tool calls, with an
**allowlisted safety layer** and a **web UI with live device mirroring**.

```
            ┌────────────────────────── Agent loop (agent.py) ──────────────────────────┐
 goal ───►  │ screenshot ─► Gemini Live session ─► tool call ─► SafetyPolicy ─► Driver   │
            │      ▲                                              (allowlist)      │     │
            │      └──────────────────── fresh screenshot ◄───────────────────────┘     │
            └────────────────────────────────────────────────────────────────────────────┘
                                         │ events + frames (WebSocket)
                                         ▼
                                  Web UI (live mirror)
```

## Architecture

| Piece | File | Role |
|---|---|---|
| Agent loop | `visionagent/agent.py` | Target-agnostic observe → decide → act loop. Only sees a `Driver`. |
| Pluggable drivers | `visionagent/drivers/` | `Driver` ABC + `WebDriver` (Playwright), `AndroidDriver` (ADB), `MockDriver`. Add a target by implementing 5 methods and registering it in `create_driver`. |
| Live API client | `visionagent/live.py` | `LiveSession` interface; `GeminiLive` wraps `google-genai` Live (TEXT out + function calling). |
| Safety layer | `visionagent/safety.py` | Default-deny action allowlist, driver-capability check, domain allowlist (incl. post-click location check), key allowlist, sensitive-text (card-number) block, step/time/rate budgets, full audit log. |
| Tools | `visionagent/tools.py` | Function schemas shown to the model (filtered by policy + driver) and dispatch. Coordinates are normalized 0-1000, so the model is resolution-independent. |
| Web UI | `visionagent/server.py`, `static/index.html` | FastAPI + WebSocket: start/stop runs, ~2 fps live mirror, action/thought log, blocked-action highlighting, pass/fail report. |

Each run writes `runs/<id>/report.json` plus a PNG per step.

## Setup

```bash
pip install -r requirements.txt
python -m playwright install chromium     # web target
cp .env.example .env                       # add GEMINI_API_KEY
```

Android: install platform-tools, enable USB debugging (or start an emulator), confirm with `adb devices`.

## Usage

```bash
# Web UI (http://127.0.0.1:8000)
python -m visionagent serve

# CLI
python -m visionagent run "Add an item to the cart and open checkout" --url https://shop.example.com
python -m visionagent run "Log in with the demo account" --target android --package com.example.app
python -m visionagent run "smoke" --target mock          # no browser/device needed
```

The web target defaults to allowing only the start URL's domain; add more with `--allow-domain`.

## Tests

```bash
python -m pytest
```

Tests use a scripted fake model, so they need no API key or device. They cover the safety policy, the
agent loop (budgets, blocked actions, domain escape), driver factory/ADB escaping and the server's
WebSocket stream.

## Extending

New target (e.g. iOS via WebDriverAgent): subclass `Driver`, set `capabilities`, implement
`screenshot/tap/type_text/scroll`, and add a branch in `drivers/__init__.py`. The agent, safety layer
and UI need no changes.
