import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from visionagent.live import LiveSession, ModelEvent, ToolCall


class ScriptedSession(LiveSession):
    """Fake model: each turn emits the next scripted tool call, then turn_complete."""

    def __init__(self, script):
        self.script = list(script)
        self.observations = []
        self.results = []

    async def send_observation(self, png, text):
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        self.observations.append(text)

    async def receive_turn(self):
        if self.script:
            name, args = self.script.pop(0)
            yield ModelEvent(tool_call=ToolCall(f"id{len(self.results)}", name, args))
        yield ModelEvent(turn_complete=True)

    async def send_tool_result(self, call, result):
        self.results.append((call.name, result))
