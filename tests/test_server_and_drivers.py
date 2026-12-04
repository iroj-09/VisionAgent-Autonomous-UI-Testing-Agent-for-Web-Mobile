import pytest
from conftest import ScriptedSession
from fastapi.testclient import TestClient

from visionagent.drivers import DriverError, create_driver
from visionagent.drivers.mobile import escape_for_input_text
from visionagent.server import create_app


def test_driver_factory():
    assert create_driver("mock").name == "mock"
    assert create_driver("android").name == "android"
    with pytest.raises(ValueError):
        create_driver("ios")


def test_adb_text_escaping():
    assert escape_for_input_text("a b") == "a%sb"
    assert escape_for_input_text("a&b") == "a\\&b"
    with pytest.raises(DriverError):
        escape_for_input_text("héllo")


def test_server_run_streams_events(tmp_path):
    script = [("tap", {"x": 500, "y": 500}), ("done", {"success": True, "summary": "ok"})]
    app = create_app(session_factory=lambda p, s: ScriptedSession(script), runs_dir=tmp_path)
    with TestClient(app) as c:
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "status"
            r = c.post("/api/run", json={"target": "mock", "goal": "demo"})
            assert r.status_code == 200
            seen = set()
            for _ in range(60):
                ev = ws.receive_json()
                seen.add(ev["type"])
                if ev["type"] == "result":
                    assert ev["success"] is True
                    break
            assert {"frame", "action", "result"} <= seen


def test_server_rejects_bad_target():
    with TestClient(create_app()) as c:
        assert c.post("/api/run", json={"target": "ios", "goal": "x"}).status_code == 400
