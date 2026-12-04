"""In-memory driver that renders a tiny fake app. Used for tests and UI demos
(no browser, device or API key needed for the driver side)."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw

from .base import Driver


class MockDriver(Driver):
    name = "mock"
    capabilities = frozenset({"tap", "type_text", "scroll", "wait", "press_key", "back", "navigate"})

    def __init__(self, size: tuple[int, int] = (400, 700)):
        self.width, self.height = size
        self.log: list[tuple] = []
        self.text = ""
        self.url = "https://example.com/"

    async def start(self) -> None:
        self.log.append(("start",))

    async def stop(self) -> None:
        self.log.append(("stop",))

    async def screenshot(self) -> bytes:
        im = Image.new("RGB", (self.width, self.height), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([40, 100, self.width - 40, 150], outline="black")
        d.text((50, 118), self.text or "type here", fill="black")
        d.rectangle([120, 200, self.width - 120, 250], fill=(30, 100, 220))
        d.text((self.width // 2 - 20, 218), "Submit", fill="white")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()

    async def tap(self, x: int, y: int) -> None:
        self.log.append(("tap", x, y))

    async def type_text(self, text: str) -> None:
        self.text += text
        self.log.append(("type_text", text))

    async def scroll(self, direction: str, amount: int = 500) -> None:
        self.log.append(("scroll", direction, amount))

    async def press_key(self, key: str) -> None:
        self.log.append(("press_key", key))

    async def back(self) -> None:
        self.log.append(("back",))

    async def navigate(self, url: str) -> None:
        self.url = url
        self.log.append(("navigate", url))

    async def location(self) -> str | None:
        return self.url
