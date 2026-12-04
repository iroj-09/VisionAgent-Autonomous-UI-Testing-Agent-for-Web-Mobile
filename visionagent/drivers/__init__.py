from __future__ import annotations

from .base import Driver, DriverError
from .mock import MockDriver

__all__ = ["Driver", "DriverError", "MockDriver", "create_driver"]


def create_driver(target: str, **opts) -> Driver:
    """Factory: the registry that makes drivers pluggable.

    target: "web" | "android" | "mock". Unused opts are ignored so callers
    (CLI / web UI) can pass one flat option dict.
    """
    if target == "web":
        from .web import WebDriver
        return WebDriver(
            start_url=opts.get("url") or "about:blank",
            headless=opts.get("headless", True),
            mobile_emulation=opts.get("mobile_emulation", False),
        )
    if target == "android":
        from .mobile import AndroidDriver
        return AndroidDriver(serial=opts.get("serial") or None, package=opts.get("package") or None)
    if target == "mock":
        return MockDriver()
    raise ValueError(f"unknown target {target!r}; choose web, android or mock")
