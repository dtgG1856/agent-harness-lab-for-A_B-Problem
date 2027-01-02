from types import SimpleNamespace

from fastapi.testclient import TestClient

from harness import webui
from harness.monitors import MonitorManager

client = TestClient(webui.app)


def test_monitors_api_crud(tmp_path, monkeypatch):
    manager = MonitorManager(
        tmp_path / "monitors.json",
        lambda monitor: "ok",
        poll_seconds=60,
        max_workers=1,
    )
    monkeypatch.setattr(webui, "_monitor_manager", manager)
    try:
        response = client.post("/api/monitors", json={
            "name": "北京天气",
            "prompt": "检查明天是否下雨",
            "interval_minutes": 60,
            "enabled": True,
        })
        assert response.status_code == 200
        monitor = response.json()
        assert monitor["name"] == "北京天气"
        assert monitor["running"] is False

        listed = client.get("/api/monitors").json()
        assert [item["id"] for item in listed] == [monitor["id"]]

        response = client.patch(
            f"/api/monitors/{monitor['id']}",
            json={
                "name": "上海天气",
                "prompt": "检查后天是否下雨",
                "enabled": False,
                "interval_minutes": 30,
            },
        )
        assert response.status_code == 200
        assert response.json()["enabled"] is False
        assert response.json()["interval_minutes"] == 30
        assert response.json()["name"] == "上海天气"
        assert response.json()["prompt"] == "检查后天是否下雨"

        response = client.post(f"/api/monitors/{monitor['id']}/run")
        assert response.status_code == 200

        response = client.delete(f"/api/monitors/{monitor['id']}")
        assert response.status_code in (200, 409)
    finally:
        manager.stop()


def test_monitor_prompt_requires_tool_read_and_baseline(monkeypatch):
    captured = {}

    class FakeClient:
        provider = "llamacpp"

    def fake_run_agent(prompt, client, **kwargs):
        captured["prompt"] = prompt
        captured["kwargs"] = kwargs
        return SimpleNamespace(final="done")

    monkeypatch.setattr(webui, "load_config", lambda: {
        "repo": "D:/agent-harness-lab-for-A_B-Problem",
        "agent": {},
    })
    monkeypatch.setattr(webui, "ModelClient", lambda *args, **kwargs: FakeClient())
    monkeypatch.setattr(webui, "run_agent", fake_run_agent)

    first = webui._run_monitor_job({
        "name": "待办任务",
        "prompt": "检查 data/todos.json 并梳理 ddl",
        "last_result": None,
    })
    assert first == "done"
    prompt = captured["prompt"]
    assert "仓库根目录：D:/agent-harness-lab-for-A_B-Problem" in prompt
    assert "read_file" in prompt
    assert "第一次运行" in prompt
    assert "无重要变化" not in prompt
    assert captured["kwargs"]["max_steps"] == 8

    webui._run_monitor_job({
        "name": "待办任务",
        "prompt": "检查 data/todos.json 并梳理 ddl",
        "last_result": "上一次的详细结果",
    })
    prompt = captured["prompt"]
    assert "上一次结果" in prompt
    assert "上一次的详细结果" in prompt
    assert "不要直接复用" in prompt
