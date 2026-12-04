"""Android driver over ADB (real device or emulator). No Appium required."""
from __future__ import annotations

import asyncio
import re

from .base import Driver, DriverError

_KEYS = {
    "enter": "KEYCODE_ENTER", "back": "KEYCODE_BACK", "home": "KEYCODE_HOME",
    "tab": "KEYCODE_TAB", "delete": "KEYCODE_DEL", "backspace": "KEYCODE_DEL",
    "escape": "KEYCODE_ESCAPE", "search": "KEYCODE_SEARCH",
}
_SHELL_SPECIAL = re.compile(r"""([()<>|;&*~"'`\\$?#\[\]{}!])""")


def escape_for_input_text(text: str) -> str:
    """Escape text for `adb shell input text` (spaces -> %s, shell chars quoted)."""
    if not text.isascii():
        raise DriverError("adb input text supports ASCII only")
    return _SHELL_SPECIAL.sub(r"\\\1", text.replace("%", "%%").replace(" ", "%s"))


class AndroidDriver(Driver):
    name = "android"
    capabilities = frozenset({"tap", "type_text", "scroll", "wait", "press_key", "back"})

    def __init__(self, serial: str | None = None, adb_path: str = "adb", package: str | None = None):
        self.serial = serial
        self.adb = adb_path
        self.package = package

    async def _adb(self, *args: str, binary: bool = False) -> bytes:
        cmd = [self.adb] + (["-s", self.serial] if self.serial else []) + list(args)
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
        except FileNotFoundError as e:
            raise DriverError("adb not found; install Android platform-tools and add to PATH") from e
        out, err = await proc.communicate()
        if proc.returncode != 0:
            raise DriverError(f"adb {' '.join(args)} failed: {err.decode(errors='replace').strip()}")
        return out

    async def start(self) -> None:
        devices = (await self._adb("devices")).decode().splitlines()[1:]
        online = [d.split()[0] for d in devices if d.strip().endswith("device")]
        if not online:
            raise DriverError("no Android device/emulator connected (check `adb devices`)")
        if self.serial and self.serial not in online:
            raise DriverError(f"device {self.serial} not online; found {online}")
        self.serial = self.serial or online[0]
        if self.package:
            await self._adb("shell", "monkey", "-p", self.package,
                            "-c", "android.intent.category.LAUNCHER", "1")
            await asyncio.sleep(2)
        await self.screenshot()

    async def stop(self) -> None:
        return None

    async def screenshot(self) -> bytes:
        png = await self._adb("exec-out", "screencap", "-p")
        self._set_size_from_png(png)
        return png

    async def tap(self, x: int, y: int) -> None:
        await self._adb("shell", "input", "tap", str(x), str(y))
        await asyncio.sleep(0.4)

    async def type_text(self, text: str) -> None:
        await self._adb("shell", "input", "text", escape_for_input_text(text))

    async def scroll(self, direction: str, amount: int = 500) -> None:
        cx, cy = self.width // 2, self.height // 2
        d = min(amount, self.height // 3 if direction in ("up", "down") else self.width // 3)
        # Revealing content below means the finger swipes *up*.
        x1, y1, x2, y2 = {
            "down": (cx, cy + d, cx, cy - d), "up": (cx, cy - d, cx, cy + d),
            "right": (cx + d, cy, cx - d, cy), "left": (cx - d, cy, cx + d, cy),
        }[direction]
        await self._adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), "300")
        await asyncio.sleep(0.4)

    async def press_key(self, key: str) -> None:
        code = _KEYS.get(key.lower())
        if not code:
            raise DriverError(f"unsupported key {key!r}; supported: {sorted(_KEYS)}")
        await self._adb("shell", "input", "keyevent", code)
        await asyncio.sleep(0.3)

    async def back(self) -> None:
        await self.press_key("back")

    async def location(self) -> str | None:
        out = (await self._adb("shell", "dumpsys", "window", "windows")).decode(errors="replace")
        m = re.search(r"mCurrentFocus=.*? ([\w.]+)/([\w.$]+)", out)
        return f"{m.group(1)}/{m.group(2)}" if m else None
