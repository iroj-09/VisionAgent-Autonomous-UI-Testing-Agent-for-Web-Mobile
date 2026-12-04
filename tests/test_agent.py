from conftest import ScriptedSession

from visionagent.agent import Agent
from visionagent.drivers import MockDriver
from visionagent.safety import SafetyPolicy


def make(script, policy=None, **kw):
    session = ScriptedSession(script)
    driver = MockDriver()
    agent = Agent(driver, policy or SafetyPolicy.from_options(domains=["example.com"]),
                  "test goal", "mock", session_factory=lambda p, s: session, runs_dir=None, **kw)
    return agent, driver, session


async def test_happy_path_converts_normalized_coords():
    agent, driver, session = make([
        ("tap", {"x": 500, "y": 500}),
        ("type_text", {"text": "hello"}),
        ("report_issue", {"description": "button misaligned", "severity": "low"}),
        ("done", {"success": True, "summary": "ok"}),
    ])
    res = await agent.run()
    assert res.success and res.steps == 2 and res.summary == "ok"
    assert driver.log[1] == ("tap", 200, 350)          # 0-1000 -> pixels on 400x700
    assert ("type_text", "hello") in driver.log
    assert res.issues[0]["description"] == "button misaligned"
    assert ("start",) in driver.log and ("stop",) in driver.log


async def test_blocked_action_never_reaches_driver():
    agent, driver, session = make([
        ("navigate", {"url": "https://evil.com"}),
        ("done", {"success": False, "summary": "gave up"}),
    ])
    res = await agent.run()
    assert not any(e[0] == "navigate" for e in driver.log)
    assert "BLOCKED" in session.results[0][1]["error"]
    assert res.audit[0]["allowed"] is False


async def test_step_budget_ends_run():
    script = [("tap", {"x": 1, "y": 1})] * 10
    agent, driver, _ = make(script, policy=SafetyPolicy(max_steps=3))
    res = await agent.run()
    assert res.steps == 3 and "budget" in res.summary


async def test_idle_model_terminates():
    agent, _, _ = make([])
    res = await agent.run()
    assert not res.success and "stopped issuing actions" in res.summary


async def test_leaving_allowed_domain_aborts():
    class Hopper(MockDriver):
        async def tap(self, x, y):
            self.url = "https://evil.com/"

    session = ScriptedSession([("tap", {"x": 1, "y": 1}), ("done", {"success": True, "summary": "x"})])
    agent = Agent(Hopper(), SafetyPolicy.from_options(domains=["example.com"]), "g", "web",
                  session_factory=lambda p, s: session, runs_dir=None)
    res = await agent.run()
    assert not res.success and "left allowed domains" in res.summary


async def test_events_and_report_written(tmp_path):
    events = []

    async def emit(e):
        events.append(e["type"])

    session = ScriptedSession([("done", {"success": True, "summary": "ok"})])
    agent = Agent(MockDriver(), SafetyPolicy(), "g", "mock", session_factory=lambda p, s: session,
                  emit=emit, runs_dir=tmp_path)
    res = await agent.run()
    assert {"frame", "action", "result", "status"} <= set(events)
    assert (tmp_path / res.run_id / "report.json").exists()
    assert (tmp_path / res.run_id / "step_000.png").exists()
