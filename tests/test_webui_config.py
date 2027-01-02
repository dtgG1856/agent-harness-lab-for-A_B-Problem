import yaml
from fastapi.testclient import TestClient

from harness import config
from harness import webui

client = TestClient(webui.app)
ENV_KEYS = (
    "HARNESS_PROVIDER",
    "HARNESS_BASE_URL",
    "HARNESS_MODEL",
    "HARNESS_API_KEY",
    "DEEPSEEK_API_KEY",
    "HARNESS_REPO",
)


def _clear_env(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def _write(path, data):
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                    encoding="utf-8")


def _setup_configs(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    public = tmp_path / "config.yaml"
    local = tmp_path / "config.local.yaml"
    _write(public, {
        "agent": {"system_prompt": "base prompt"},
        "repo": r"D:\base",
        "client": {
            "provider": "deepseek",
            "base_url": "https://flat.example",
            "model": "flat-model",
        },
    })
    _write(local, {
        "agent": {"system_prompt": "local prompt"},
        "repo": r"D:\local",
        "client": {
            "provider": "deepseek",
            "base_url": "https://local.example",
            "model": "local-model",
            "api_key": "sk-secret-test",
        },
    })
    monkeypatch.setattr(config, "DEFAULT_PATH", public)
    monkeypatch.setattr(config, "LOCAL_PATH", local)
    return public, local


def test_config_masks_key_and_migrates_on_form_save(tmp_path, monkeypatch):
    public, local = _setup_configs(tmp_path, monkeypatch)
    public_before = public.read_text(encoding="utf-8")

    response = client.get("/api/config")
    assert response.status_code == 200
    assert "sk-secret-test" not in response.text
    data = response.json()
    assert data["provider"] == "deepseek"
    assert data["repo"] == r"D:\local"
    assert data["system_prompt"] == "local prompt"
    assert data["providers"]["deepseek"]["api_key_set"] is True
    assert data["providers"]["deepseek"]["api_key_from_env"] is False
    assert data["target"] == "config.local.yaml"
    assert "api_key_mask" in data

    response = client.put("/api/config", json={
        "provider": "llamacpp",
        "repo": r"D:\new",
        "system_prompt": "new prompt",
        "providers": {
            "deepseek": {
                "base_url": "https://api2.example",
                "model": "deepseek-v2",
            },
            "llamacpp": {
                "base_url": "http://127.0.0.1:9000/v1",
                "model": "Local-Model",
            },
        },
    })
    assert response.status_code == 200
    assert "sk-secret-test" not in response.text

    saved_public = yaml.safe_load(public.read_text(encoding="utf-8"))
    saved_local = yaml.safe_load(local.read_text(encoding="utf-8"))
    assert public.read_text(encoding="utf-8") == public_before
    assert saved_local["client"]["provider"] == "llamacpp"
    assert "base_url" not in saved_local["client"]
    assert "model" not in saved_local["client"]
    assert "api_key" not in saved_local["client"]
    assert saved_local["repo"] == r"D:\new"
    assert saved_local["agent"]["system_prompt"] == "new prompt"
    assert saved_local["providers"]["deepseek"]["base_url"] == "https://api2.example"
    assert saved_local["providers"]["deepseek"]["model"] == "deepseek-v2"
    assert saved_local["providers"]["deepseek"]["api_key"] == "sk-secret-test"
    assert saved_local["providers"]["llamacpp"]["base_url"] == "http://127.0.0.1:9000/v1"
    assert saved_local["providers"]["llamacpp"]["model"] == "Local-Model"

    data = response.json()
    assert data["provider"] == "llamacpp"
    assert data["providers"]["deepseek"]["api_key_set"] is True

    response = client.put("/api/config", json={
        "provider": "llamacpp",
        "repo": r"D:\new",
        "system_prompt": "new prompt",
        "providers": {
            "deepseek": {
                "base_url": "https://api2.example",
                "model": "deepseek-v2",
            },
            "llamacpp": {
                "base_url": "http://127.0.0.1:9000/v1",
                "model": "Local-Model",
                "api_key": "sk-new-local",
            },
        },
    })
    assert response.status_code == 200
    assert "sk-new-local" not in response.text
    saved_local = yaml.safe_load(local.read_text(encoding="utf-8"))
    assert saved_local["providers"]["llamacpp"]["api_key"] == "sk-new-local"
    assert saved_local["providers"]["deepseek"]["api_key"] == "sk-secret-test"
    assert public.read_text(encoding="utf-8") == public_before


def test_config_yaml_masks_and_preserves_local_api_keys(tmp_path, monkeypatch):
    public, local = _setup_configs(tmp_path, monkeypatch)
    public_before = public.read_text(encoding="utf-8")
    response = client.get("/api/config/yaml")
    assert response.status_code == 200
    data = response.json()
    assert data["file"] == "config.local.yaml"
    assert "sk-secret-test" not in response.text
    assert webui.API_KEY_MASK in data["text"]

    masked = yaml.safe_load(data["text"])
    masked["client"]["api_key"] = "sk-raw"
    response = client.put("/api/config/yaml", json={
        "text": yaml.safe_dump(masked, allow_unicode=True, sort_keys=False),
    })
    assert response.status_code == 400
    assert "form" in response.text
    saved_local = yaml.safe_load(local.read_text(encoding="utf-8"))
    assert saved_local["client"]["api_key"] == "sk-secret-test"

    masked = yaml.safe_load(data["text"])
    masked["agent"]["system_prompt"] = "yaml prompt"
    masked["repo"] = "D:/from-yaml"
    response = client.put("/api/config/yaml", json={
        "text": yaml.safe_dump(masked, allow_unicode=True, sort_keys=False),
    })
    assert response.status_code == 200
    assert "sk-secret-test" not in response.text
    saved_local = yaml.safe_load(local.read_text(encoding="utf-8"))
    assert saved_local["agent"]["system_prompt"] == "yaml prompt"
    assert saved_local["repo"] == "D:/from-yaml"
    assert saved_local["client"]["api_key"] == "sk-secret-test"
    assert public.read_text(encoding="utf-8") == public_before


def test_config_env_overrides_are_reported(tmp_path, monkeypatch):
    _setup_configs(tmp_path, monkeypatch)
    monkeypatch.setenv("HARNESS_PROVIDER", "deepseek")
    response = client.get("/api/config")
    assert response.status_code == 200
    data = response.json()
    assert "HARNESS_PROVIDER" in data["env_overrides"]
    assert data["target"] == "config.local.yaml"


def test_config_errors_do_not_leak_or_block_recovery(tmp_path, monkeypatch):
    public, local = _setup_configs(tmp_path, monkeypatch)
    local.write_text(
        "foo: [bar\n  api_key: sk-should-not-leak\n",
        encoding="utf-8",
    )

    for url in ("/api/config", "/api/config/yaml"):
        response = client.get(url)
        assert response.status_code == 500
        assert "sk-should-not-leak" not in response.text
        assert "<unicode string>" not in response.text

    response = client.post("/api/chat", json={"message": "hello"})
    assert response.status_code == 200
    assert "sk-should-not-leak" not in response.text

    response = client.put("/api/config", json={
        "provider": "deepseek",
        "repo": "",
        "system_prompt": "x",
        "providers": {
            "deepseek": {
                "base_url": "https://api.deepseek.com",
                "model": "deepseek-flash",
            },
        },
    })
    assert response.status_code == 500
    assert "sk-should-not-leak" not in response.text

    response = client.put("/api/config/yaml", json={
        "text": "foo: [bar\n  api_key: sk-typed-by-user\n",
    })
    assert response.status_code == 400
    assert "sk-typed-by-user" not in response.text

    response = client.put("/api/config/yaml", json={
        "text": "agent:\n  system_prompt: recovered\nrepo: D:/recovered\n",
    })
    assert response.status_code == 200
    assert response.json()["system_prompt"] == "recovered"
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.json()["repo"] == "D:/recovered"


def test_form_save_preserves_unsupported_provider_flat_settings(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    public = tmp_path / "config.yaml"
    local = tmp_path / "config.local.yaml"
    public.write_text("{}\n", encoding="utf-8")
    local.write_text(
        "client:\n"
        "  provider: openai-compatible\n"
        "  base_url: https://example.invalid/v1\n"
        "  model: custom-model\n"
        "  api_key: sk-keep-me\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "DEFAULT_PATH", public)
    monkeypatch.setattr(config, "LOCAL_PATH", local)

    response = client.put("/api/config", json={
        "provider": "deepseek",
        "repo": "D:/x",
        "system_prompt": "x",
        "providers": {
            "deepseek": {
                "base_url": "https://api.deepseek.com",
                "model": "deepseek-flash",
            },
            "llamacpp": {
                "base_url": "http://127.0.0.1:8080/v1",
                "model": "Qwen3-8B",
            },
        },
    })
    assert response.status_code == 200
    assert "sk-keep-me" not in response.text
    saved_local = yaml.safe_load(local.read_text(encoding="utf-8"))
    old_profile = saved_local["providers"]["openai-compatible"]
    assert old_profile["base_url"] == "https://example.invalid/v1"
    assert old_profile["model"] == "custom-model"
    assert old_profile["api_key"] == "sk-keep-me"
    assert saved_local["client"]["provider"] == "deepseek"
