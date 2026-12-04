"""Tool (function-calling) schema exposed to the model, and dispatch to a Driver."""
from __future__ import annotations

from .drivers.base import Driver

_COORD = {"type": "INTEGER", "description": "Normalized 0-1000 (0,0 = top-left, 1000,1000 = bottom-right)"}

TOOL_SPECS: list[dict] = [
    {"name": "tap", "description": "Tap/click a point on the screen.",
     "parameters": {"type": "OBJECT", "properties": {"x": _COORD, "y": _COORD}, "required": ["x", "y"]}},
    {"name": "type_text", "description": "Type text into the currently focused field. Tap the field first.",
     "parameters": {"type": "OBJECT", "properties": {"text": {"type": "STRING"}}, "required": ["text"]}},
    {"name": "scroll", "description": "Scroll to reveal more content in the given direction.",
     "parameters": {"type": "OBJECT", "properties": {
         "direction": {"type": "STRING", "enum": ["up", "down", "left", "right"]},
         "amount": {"type": "INTEGER", "description": "Pixels, default 500"}}, "required": ["direction"]}},
    {"name": "press_key", "description": "Press a key: enter, tab, escape, backspace, home, back, arrow keys.",
     "parameters": {"type": "OBJECT", "properties": {"key": {"type": "STRING"}}, "required": ["key"]}},
    {"name": "back", "description": "Navigate back.", "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "navigate", "description": "Open a URL (web targets only, allowlisted domains only).",
     "parameters": {"type": "OBJECT", "properties": {"url": {"type": "STRING"}}, "required": ["url"]}},
    {"name": "wait", "description": "Wait for the UI to update (max 10 seconds).",
     "parameters": {"type": "OBJECT", "properties": {"seconds": {"type": "NUMBER"}}, "required": ["seconds"]}},
    {"name": "report_issue", "description": "Record a UI bug, visual defect or unexpected behavior you observed.",
     "parameters": {"type": "OBJECT", "properties": {
         "description": {"type": "STRING"},
         "severity": {"type": "STRING", "enum": ["low", "medium", "high"]}}, "required": ["description"]}},
    {"name": "done", "description": "Finish the test. Call when the goal is achieved or cannot be achieved.",
     "parameters": {"type": "OBJECT", "properties": {
         "success": {"type": "BOOLEAN"}, "summary": {"type": "STRING"}}, "required": ["success", "summary"]}},
]


def specs_for(allowed: frozenset[str], caps: frozenset[str]) -> list[dict]:
    """Only advertise tools the policy allows AND the driver supports."""
    internal = {"report_issue", "done"}
    return [s for s in TOOL_SPECS if s["name"] in allowed and (s["name"] in caps or s["name"] in internal)]


async def execute(driver: Driver, action: str, args: dict) -> str:
    """Run a (pre-approved) action on the driver. Returns a short result string."""
    if action == "tap":
        px, py = driver.to_pixels(args["x"], args["y"])
        await driver.tap(px, py)
        return f"tapped ({args['x']},{args['y']})"
    if action == "type_text":
        await driver.type_text(str(args["text"]))
        return "typed"
    if action == "scroll":
        await driver.scroll(str(args["direction"]).lower(), int(args.get("amount") or 500))
        return f"scrolled {args['direction']}"
    if action == "press_key":
        await driver.press_key(str(args["key"]).lower())
        return f"pressed {args['key']}"
    if action == "back":
        await driver.back()
        return "went back"
    if action == "navigate":
        await driver.navigate(str(args["url"]))
        return f"navigated to {args['url']}"
    if action == "wait":
        import asyncio
        await asyncio.sleep(float(args.get("seconds", 1)))
        return "waited"
    raise ValueError(f"unknown action {action}")
