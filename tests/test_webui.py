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

    assert client.delete(f"/api/todos/{created['id']}").json() == {"ok": True}
    assert client.get("/api/todos").json() == []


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
