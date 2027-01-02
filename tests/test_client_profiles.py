from harness.client import ModelClient


ENV_KEYS = (
    "HARNESS_PROVIDER",
    "HARNESS_BASE_URL",
    "HARNESS_MODEL",
    "HARNESS_API_KEY",
    "DEEPSEEK_API_KEY",
)


def _clear_env(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_provider_profiles_are_provider_specific(monkeypatch):
    _clear_env(monkeypatch)
    cfg = {
        "client": {
            "provider": "deepseek",
            "base_url": "https://flat.example",
            "model": "flat-model",
            "api_key": "flat-key",
        },
        "providers": {
            "deepseek": {
                "base_url": "https://profile.example",
                "model": "profile-model",
                "api_key": "profile-key",
            },
            "llamacpp": {
                "base_url": "http://127.0.0.1:9090/v1",
                "model": "Local-Model",
                "api_key": "local-key",
            },
        },
    }

    deepseek = ModelClient(cfg=cfg)
    assert deepseek.provider == "deepseek"
    assert deepseek.base_url == "https://profile.example"
    assert deepseek.model == "profile-model"
    assert deepseek.api_key == "profile-key"

    local = ModelClient(provider="llamacpp", cfg=cfg)
    assert local.provider == "llamacpp"
    assert local.base_url == "http://127.0.0.1:9090/v1"
    assert local.model == "Local-Model"
    assert local.api_key == "local-key"


def test_flat_client_is_still_supported(monkeypatch):
    _clear_env(monkeypatch)
    cfg = {
        "client": {
            "provider": "deepseek",
            "base_url": "https://flat.example",
            "model": "flat-model",
            "api_key": "flat-key",
        },
    }
    client = ModelClient(cfg=cfg)
    assert client.base_url == "https://flat.example"
    assert client.model == "flat-model"
    assert client.api_key == "flat-key"


def test_switching_provider_without_profile_does_not_reuse_other_provider_credentials(monkeypatch):
    _clear_env(monkeypatch)
    cfg = {
        "client": {
            "provider": "deepseek",
            "base_url": "https://flat.example",
            "model": "flat-model",
            "api_key": "deepseek-key",
        },
    }
    monkeypatch.setattr(ModelClient, "_auto_model", lambda self: "qwen3-8b")
    local = ModelClient(provider="llamacpp", cfg=cfg)
    assert local.provider == "llamacpp"
    assert local.base_url == "http://127.0.0.1:8080/v1"
    assert local.model == "qwen3-8b"
    assert local.api_key == "llama"
