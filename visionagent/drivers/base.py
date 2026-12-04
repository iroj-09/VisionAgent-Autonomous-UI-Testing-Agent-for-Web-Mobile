"""Driver interface: the only thing the agent loop knows about a target."""
from __future__ import annotations

import abc
import io

from PIL import Image


class DriverError(RuntimeError):
    pass


class Driver(abc.ABC):
    """A controllable UI target (browser page, Android device, ...).

    Coordinates passed to tap() are *normalized* to a 0-1000 grid so the model
    does not need to know the real resolution. Drivers convert to pixels.
    """

    name: str = "driver"
    #: Actions this driver can physically perform. The safety layer intersects
    #: this with the user's allowlist.
    capabilities: frozenset[str] = frozenset({"tap", "type_text", "scroll", "wait"})

    width: int = 0
    height: int = 0

    async def __aenter__(self) -> "Driver":
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.stop()

    @abc.abstractmethod
    async def start(self) -> None: ...

    @abc.abstractmethod
    async def stop(self) -> None: ...

    @abc.abstractmethod
    async def screenshot(self) -> bytes:
        """Return the current screen as PNG bytes (also updates width/height)."""

    @abc.abstractmethod
    async def tap(self, x: int, y: int) -> None:
        """Tap at pixel coordinates."""

    @abc.abstractmethod
    async def type_text(self, text: str) -> None: ...

    @abc.abstractmethod
    async def scroll(self, direction: str, amount: int = 500) -> None:
        """direction: up|down|left|right = which way the *content* is revealed."""

    async def press_key(self, key: str) -> None:
        raise DriverError(f"{self.name} does not support press_key")

    async def back(self) -> None:
        raise DriverError(f"{self.name} does not support back")

    async def navigate(self, url: str) -> None:
        raise DriverError(f"{self.name} does not support navigate")

    async def location(self) -> str | None:
        """Current URL / foreground activity, used by the safety layer."""
        return None

    # -- helpers -------------------------------------------------------------
    def to_pixels(self, nx: int, ny: int) -> tuple[int, int]:
        nx = max(0, min(1000, int(nx)))
        ny = max(0, min(1000, int(ny)))
        return round(nx / 1000 * (self.width - 1)), round(ny / 1000 * (self.height - 1))

    def _set_size_from_png(self, png: bytes) -> None:
        with Image.open(io.BytesIO(png)) as im:
            self.width, self.height = im.size
