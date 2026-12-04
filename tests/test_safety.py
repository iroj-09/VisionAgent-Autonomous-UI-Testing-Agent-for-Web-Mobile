from visionagent.drivers import MockDriver
from visionagent.safety import SafetyPolicy
from visionagent.tools import specs_for

CAPS = MockDriver.capabilities


def test_default_deny_unknown_action():
    assert not SafetyPolicy().check("rm_rf", {}, CAPS).allowed


def test_allowlist_restricts_actions():
    p = SafetyPolicy.from_options(actions=["tap", "done"])
    assert p.check("tap", {"x": 1, "y": 1}, CAPS).allowed
    assert not p.check("type_text", {"text": "hi"}, CAPS).allowed


def test_driver_capabilities_enforced():
    caps = frozenset({"tap"})
    assert not SafetyPolicy().check("navigate", {"url": "https://a.com"}, caps).allowed


def test_domain_allowlist():
    p = SafetyPolicy.from_options(domains=["example.com"])
    assert p.check("navigate", {"url": "https://example.com/x"}, CAPS).allowed
    assert p.check("navigate", {"url": "https://app.example.com"}, CAPS).allowed
    assert not p.check("navigate", {"url": "https://evil.com"}, CAPS).allowed
    assert not p.check("navigate", {"url": "https://example.com.evil.com"}, CAPS).allowed
    assert not p.check("navigate", {"url": "file:///etc/passwd"}, CAPS).allowed
    assert not p.check("navigate", {"url": "javascript:alert(1)"}, CAPS).allowed


def test_sensitive_text_blocked():
    p = SafetyPolicy()
    assert not p.check("type_text", {"text": "4111 1111 1111 1111"}, CAPS).allowed
    assert not p.check("type_text", {"text": "x" * 500}, CAPS).allowed
    assert p.check("type_text", {"text": "test@example.com"}, CAPS).allowed


def test_key_allowlist_and_step_budget():
    p = SafetyPolicy(max_steps=2)
    assert not p.check("press_key", {"key": "F12"}, CAPS).allowed  # counts as a step
    assert p.check("press_key", {"key": "enter"}, CAPS).allowed
    assert not p.check("tap", {"x": 1, "y": 1}, CAPS).allowed      # budget exhausted
    assert p.audit and p.audit[-1]["allowed"] is False


def test_post_action_location_check():
    p = SafetyPolicy.from_options(domains=["example.com"])
    assert p.location_ok("https://example.com/a", "web").allowed
    assert not p.location_ok("https://evil.com", "web").allowed
    assert p.location_ok("com.app/.Main", "android").allowed


def test_tool_specs_filtered():
    names = {s["name"] for s in specs_for(frozenset({"tap", "done"}), CAPS)}
    assert names == {"tap", "done"}
