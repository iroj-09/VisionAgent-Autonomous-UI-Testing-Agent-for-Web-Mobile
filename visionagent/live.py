"""Live-session abstraction. The agent loop talks to a LiveSession; GeminiLive
is the real implementation (Gemini Live API), tests use scripted fakes."""
from __future__ import annotations

import abc
import os
from dataclasses import dataclass, field
from typing import Any, AsyncIterator


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelEvent:
    """One item from the model: text, a tool call, or end-of-turn."""
    text: str | None = None
    tool_call: ToolCall | None = None
    turn_complete: bool = False


class LiveSession(abc.ABC):
    @abc.abstractmethod
    async def send_observation(self, png: bytes, text: str) -> None:
        """Send the current screenshot plus a text note as a new user turn."""

    @abc.abstractmethod
    def receive_turn(self) -> AsyncIterator[ModelEvent]:
        """Yield events until the model finishes its turn."""

    @abc.abstractmethod
    async def send_tool_result(self, call: ToolCall, result: dict) -> None: ...

    async def __aenter__(self) -> "LiveSession":
        return self

    async def __aexit__(self, *exc) -> None:
        return None


class GeminiLive(LiveSession):
    """Gemini Live API session (google-genai SDK), TEXT output + function calling."""

    def __init__(self, system_prompt: str, tool_specs: list[dict],
                 model: str | None = None, api_key: str | None = None):
        self.system_prompt = system_prompt
        self.tool_specs = tool_specs
        self.model = model or os.getenv("VISIONAGENT_MODEL", "gemini-2.0-flash-live-001")
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self._cm = None
        self._session = None
        self._types = None

    async def __aenter__(self) -> "GeminiLive":
        if not self.api_key:
            raise RuntimeError("Set GEMINI_API_KEY (see .env.example)")
        from google import genai
        from google.genai import types

        self._types = types
        client = genai.Client(api_key=self.api_key)
        config = types.LiveConnectConfig(
            response_modalities=["TEXT"],
            system_instruction=self.system_prompt,
            tools=[types.Tool(function_declarations=self.tool_specs)],
        )
        self._cm = client.aio.live.connect(model=self.model, config=config)
        self._session = await self._cm.__aenter__()
        return self

    async def __aexit__(self, *exc) -> None:
        if self._cm:
            await self._cm.__aexit__(*exc)

    async def send_observation(self, png: bytes, text: str) -> None:
        t = self._types
        content = t.Content(role="user", parts=[
            t.Part(text=text),
            t.Part(inline_data=t.Blob(data=png, mime_type="image/png")),
        ])
        await self._session.send_client_content(turns=content, turn_complete=True)

    async def receive_turn(self) -> AsyncIterator[ModelEvent]:
        async for msg in self._session.receive():
            if getattr(msg, "tool_call", None):
                for fc in msg.tool_call.function_calls:
                    yield ModelEvent(tool_call=ToolCall(fc.id, fc.name, dict(fc.args or {})))
            if getattr(msg, "text", None):
                yield ModelEvent(text=msg.text)
            sc = getattr(msg, "server_content", None)
            if sc and getattr(sc, "turn_complete", False):
                yield ModelEvent(turn_complete=True)
                return

    async def send_tool_result(self, call: ToolCall, result: dict) -> None:
        t = self._types
        await self._session.send_tool_response(function_responses=[
            t.FunctionResponse(id=call.id, name=call.name, response=result)
        ])
