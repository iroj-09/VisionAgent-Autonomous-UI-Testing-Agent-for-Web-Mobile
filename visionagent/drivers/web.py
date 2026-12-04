"""Web driver backed by Playwright (Chromium)."""
from __future__ import annotations

from .base import Driver, DriverError


class WebDriver(Driver):
    name = "web"
    capabilities = frozenset(
        {"tap", "type_text", "scroll", "wait", "press_key", "back", "navigate"}
    )

    def __init__(
        self,
        start_url: str = "about:blank",
        headless: bool = True,
        viewport: tuple[int, int] = (1280, 800),
        mobile_emulation: bool = False,
    ):
        self.start_url = start_url
        self.headless = headless
        self.viewport = viewport
        self.mobile_emulation = mobile_emulation
        self._pw = None
        self._browser = None
        self._page = None

    async def start(self) -> None:
        try:
            from playwright.async_api import async_playwright
        except ImportError as e:  # pragma: no cover
            raise DriverError("playwright not installed: pip install playwright && playwright install chromium") from e
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=self.headless)
        kwargs = {"viewport": {"width": self.viewport[0], "height": self.viewport[1]}}
        if self.mobile_emulation:
            kwargs = dict(self._pw.devices["Pixel 7"])
        ctx = await self._browser.new_context(**kwargs)
        self._page = await ctx.new_page()
        await self._page.goto(self.start_url)
        self.width, self.height = self.viewport

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()
        self._browser = self._pw = self._page = None

    async def screenshot(self) -> bytes:
        png = await self._page.screenshot(type="png")
        self._set_size_from_png(png)
        return png

    async def tap(self, x: int, y: int) -> None:
        await self._page.mouse.click(x, y)
        await self._settle()

    async def type_text(self, text: str) -> None:
        await self._page.keyboard.type(text, delay=20)

    async def scroll(self, direction: str, amount: int = 500) -> None:
        dx, dy = {
            "down": (0, amount), "up": (0, -amount),
            "right": (amount, 0), "left": (-amount, 0),
        }[direction]
        await self._page.mouse.wheel(dx, dy)
        await self._page.wait_for_timeout(250)

    async def press_key(self, key: str) -> None:
        await self._page.keyboard.press(key)
        await self._settle()

    async def back(self) -> None:
        await self._page.go_back()

    async def navigate(self, url: str) -> None:
        await self._page.goto(url)

    async def location(self) -> str | None:
        return self._page.url

    async def _settle(self) -> None:
        try:
            await self._page.wait_for_load_state("domcontentloaded", timeout=2000)
        except Exception:
            pass
        await self._page.wait_for_timeout(200)
