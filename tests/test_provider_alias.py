from harness.client import ModelClient, normalize_provider


def test_provider_alias_normalization():
    assert normalize_provider("llama") == "llamacpp"
    assert normalize_provider("llama.cpp") == "llamacpp"
    assert normalize_provider("local") == "llamacpp"
    assert normalize_provider("llamacpp") == "llamacpp"
    assert normalize_provider("deepseek") == "deepseek"


def test_legacy_llama_provider_uses_flat_config(monkeypatch):
    for key in ("HARNESS_PROVIDER", "HARNESS_BASE_URL", "HARNESS_MODEL",
                "HARNESS_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    cfg = {
        "client": {
            "provider": "llama",
            "base_url": "http://127.0.0.1:19000/v1",
            "model": "Local-Model",
            "api_key": "local-key",
        },
    }
    client = ModelClient(provider="llamacpp", cfg=cfg)
    assert client.provider == "llamacpp"
    assert client.base_url == "http://127.0.0.1:19000/v1"
    assert client.model == "Local-Model"
    assert client.api_key == "local-key"
