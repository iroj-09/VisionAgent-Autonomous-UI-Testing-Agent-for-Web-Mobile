"""Allowlisted safety layer. Every model-proposed action passes through
SafetyPolicy.check() *before* it reaches a driver. Default-deny."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

#: Actions enabled by default. Anything not listed is rejected.
DEFAULT_ALLOWED_ACTIONS = frozenset(
    {"tap", "type_text", "scroll", "press_key", "back", "wait", "navigate", "report_issue", "done"}
)
#: Keys the agent may press (allowlist, not blocklist).
ALLOWED_KEYS = frozenset({"enter", "tab", "escape", "backspace", "delete", "home", "back",
                          "arrowdown", "arrowup", "arrowleft", "arrowright", "pagedown", "pageup", "search"})
#: Card-number-like digit runs are never typed (13-19 digits, optional separators).
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")

# Actions whose effect is purely internal (never touch the target).
_INTERNAL = {"done", "report_issue", "wait"}


@dataclass
class Decision:
    allowed: bool
    reason: str = ""


@dataclass
class SafetyPolicy:
    allowed_actions: frozenset[str] = DEFAULT_ALLOWED_ACTIONS
    allowed_domains: tuple[str, ...] = ()      # empty = no web navigation allowed
    max_steps: int = 40
    max_seconds: float = 300.0
    max_text_len: int = 200
    blocked_text_patterns: tuple[re.Pattern, ...] = (_CARD_RE,)
    max_actions_per_minute: int = 90
    audit: list[dict] = field(default_factory=list)
    _started: float = field(default_factory=time.monotonic)
    _recent: list[float] = field(default_factory=list)
    steps: int = 0

    # -- construction helpers ------------------------------------------------
    @classmethod
    def from_options(cls, actions=None, domains=None, **kw) -> "SafetyPolicy":
        return cls(
            allowed_actions=frozenset(actions) if actions else DEFAULT_ALLOWED_ACTIONS,
            allowed_domains=tuple(d.strip().lower() for d in (domains or []) if d.strip()),
            **kw,
        )

    # -- checks --------------------------------------------------------------
    def domain_ok(self, url: str) -> bool:
        if url.startswith("about:blank"):
            return True
        host = (urlparse(url).hostname or "").lower()
        if urlparse(url).scheme not in ("http", "https"):
            return False
        return any(host == d or host.endswith("." + d) for d in self.allowed_domains)

    def check(self, action: str, args: dict, driver_caps: frozenset[str]) -> Decision:
        d = self._check(action, args or {}, driver_caps)
        self.audit.append({"action": action, "args": args, "allowed": d.allowed, "reason": d.reason})
        return d

    def _check(self, action: str, args: dict, caps: frozenset[str]) -> Decision:
        if action not in self.allowed_actions:
            return Decision(False, f"action '{action}' is not in the allowlist")
        if action not in _INTERNAL and action not in caps:
            return Decision(False, f"action '{action}' is not supported by this target")
        if action not in _INTERNAL:
            self.steps += 1
            if self.steps > self.max_steps:
                return Decision(False, f"step budget exceeded ({self.max_steps})")
            if time.monotonic() - self._started > self.max_seconds:
                return Decision(False, f"time budget exceeded ({self.max_seconds:.0f}s)")
            now = time.monotonic()
            self._recent = [t for t in self._recent if now - t < 60] + [now]
            if len(self._recent) > self.max_actions_per_minute:
                return Decision(False, "rate limit exceeded")

        if action == "navigate":
            url = str(args.get("url", ""))
            if not self.domain_ok(url):
                return Decision(False, f"URL not on domain allowlist: {url!r}")
        elif action == "type_text":
            text = str(args.get("text", ""))
            if len(text) > self.max_text_len:
                return Decision(False, f"text longer than {self.max_text_len} chars")
            for pat in self.blocked_text_patterns:
                if pat.search(text):
                    return Decision(False, "text matches a blocked sensitive-data pattern")
        elif action == "press_key":
            if str(args.get("key", "")).lower() not in ALLOWED_KEYS:
                return Decision(False, f"key {args.get('key')!r} not allowed")
        elif action == "scroll":
            if str(args.get("direction", "")).lower() not in {"up", "down", "left", "right"}:
                return Decision(False, "invalid scroll direction")
        elif action == "wait":
            if not 0 < float(args.get("seconds", 1)) <= 10:
                return Decision(False, "wait must be 0-10 seconds")
        return Decision(True)

    def location_ok(self, location: str | None, target: str) -> Decision:
        """Post-action check: a click may have navigated off the allowed domains."""
        if target == "web" and location and not self.domain_ok(location):
            return Decision(False, f"page left allowed domains: {location}")
        return Decision(True)
