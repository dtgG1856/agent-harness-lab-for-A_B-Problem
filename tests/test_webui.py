from fastapi.testclient import TestClient

from harness import webui

client = TestClient(webui.app)


def test_health_and_skills():
    assert client.get("/api/health").json() == {"ok": True}
    skills = client.get("/api/skills").json()
    assert any(skill["name"] == "a-b-problem" for skill in skills)


def test_todos_crud(monkeypatch, tmp_path):
    monkeypatch.setattr(webui, "DATA_DIR", tmp_path)
    monkeypatch.setattr(webui, "TODO_FILE", tmp_path / "todos.json")

    created = client.post("/api/todos", json={"text": "  review eval  "}).json()
    assert created["text"] == "review eval"
    assert created["done"] is False
    assert created["id"]

    listed = client.get("/api/todos").json()
    assert [item["id"] for item in listed] == [created["id"]]

    updated = client.patch(f"/api/todos/{created['id']}", json={"done": True}).json()
    assert updated["done"] is True

    renamed = client.patch(
        f"/api/todos/{created['id']}", json={"text": "  review eval v2  "}).json()
    assert renamed["text"] == "review eval v2"
    assert renamed["done"] is True

    assert client.delete(f"/api/todos/{created['id']}").json() == {"ok": True}
    assert client.get("/api/todos").json() == []


def test_todos_corrupt_file_is_not_silently_overwritten(monkeypatch, tmp_path):
    monkeypatch.setattr(webui, "DATA_DIR", tmp_path)
    monkeypatch.setattr(webui, "TODO_FILE", tmp_path / "todos.json")
    webui.TODO_FILE.write_text("{ broken json", encoding="utf-8")

    assert client.get("/api/todos").status_code == 500
    response = client.post("/api/todos", json={"text": "should not overwrite"})
    assert response.status_code == 500
    assert webui.TODO_FILE.read_text(encoding="utf-8") == "{ broken json"

    webui.TODO_FILE.write_text('{"not": "a list"}', encoding="utf-8")
    assert client.get("/api/todos").status_code == 500
    response = client.post("/api/todos", json={"text": "still not overwrite"})
    assert response.status_code == 500
    assert webui.TODO_FILE.read_text(encoding="utf-8") == '{"not": "a list"}'


def test_chat_sse_with_fake_agent(monkeypatch):
    monkeypatch.setattr(webui, "ModelClient", lambda *a, **k: object())

    def fake_run_agent(prompt, model, **kwargs):
        emit = kwargs["emit"]
        emit({"event": "run_start", "prompt": prompt,
              "provider": "fake", "model": "fake"})
        emit({"event": "run_end", "steps": 1, "final": "ok"})

    monkeypatch.setattr(webui, "run_agent", fake_run_agent)
    response = client.post("/api/chat", json={"message": "hello", "skills": []})
    assert response.status_code == 200
    assert '"event": "run_start"' in response.text
    assert '"event": "run_end"' in response.text


def test_system_api(monkeypatch):
    monkeypatch.setattr(webui, "_gpu_sample", lambda: {
        "available": True,
        "name": "Fake GPU",
        "vram_percent": 50.0,
        "vram_used_gb": 4.0,
        "vram_total_gb": 8.0,
        "util_percent": 35.0,
        "temp_c": 50.0,
    })
    data = client.get("/api/system").json()
    assert data["cpu"]["percent"] >= 0
    assert data["memory"]["total_gb"] > 0
    assert data["gpu"]["available"] is True
    assert data["gpu"]["name"] == "Fake GPU"


def test_gpu_sample_unavailable(monkeypatch):
    monkeypatch.setattr(webui.shutil, "which", lambda name: None)
    assert webui._gpu_sample()["available"] is False


def test_gpu_sample_parse(monkeypatch):
    class Proc:
        returncode = 0
        stdout = "Fake GPU, 8192, 4096, 35, 50\n"
        stderr = ""

    monkeypatch.setattr(webui.shutil, "which", lambda name: "nvidia-smi")
    monkeypatch.setattr(webui.subprocess, "run", lambda *args, **kwargs: Proc())
    gpu = webui._gpu_sample()
    assert gpu["available"] is True
    assert gpu["vram_total_gb"] == 8.0
    assert gpu["vram_used_gb"] == 4.0
    assert gpu["vram_percent"] == 50.0
    assert gpu["util_percent"] == 35.0
    assert gpu["temp_c"] == 50.0


def test_chat_provider_override(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, provider=None, cfg=None):
            captured["provider"] = provider

    def fake_run_agent(prompt, client, **kwargs):
        emit = kwargs["emit"]
        emit({"event": "run_start", "prompt": prompt,
              "provider": "fake", "model": "fake"})
        emit({"event": "run_end", "steps": 1, "final": "done"})

    monkeypatch.setattr(webui, "ModelClient", FakeClient)
    monkeypatch.setattr(webui, "run_agent", fake_run_agent)
    response = client.post("/api/chat", json={
        "message": "hello", "skills": [], "provider": "llamacpp",
    })
    assert response.status_code == 200
    assert captured["provider"] == "llamacpp"


def test_chat_rejects_unknown_provider():
    response = client.post("/api/chat", json={
        "message": "hello", "provider": "unknown",
    })
    assert response.status_code == 400


def test_provider_gate_serializes_local_and_limits_cloud():
    gate = webui.ProviderGate()
    local = gate._semaphore("llamacpp")
    assert local.acquire(blocking=False) is True
    assert local.acquire(blocking=False) is False
    local.release()

    cloud = gate._semaphore("deepseek")
    acquired = [cloud.acquire(blocking=False) for _ in range(4)]
    assert acquired == [True, True, True, True]
    assert cloud.acquire(blocking=False) is False
    for _ in range(4):
        cloud.release()
