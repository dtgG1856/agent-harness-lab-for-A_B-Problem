import pytest
from harness import config


def _write(p, text):
    p.write_text(text, encoding="utf-8")


def test_default_and_local_merge(tmp_path, monkeypatch):
    _write(tmp_path / "config.yaml", "agent:\n  system_prompt: default\n")
    _write(tmp_path / "config.local.yaml", "agent:\n  system_prompt: local\n")
    monkeypatch.setattr(config, "DEFAULT_PATH", tmp_path / "config.yaml")
    monkeypatch.setattr(config, "LOCAL_PATH", tmp_path / "config.local.yaml")
    cfg = config.load_config()
    assert config.system_prompt(cfg, "fallback") == "local"


def test_only_default(tmp_path, monkeypatch):
    _write(tmp_path / "config.yaml", "agent:\n  system_prompt: default\n")
    monkeypatch.setattr(config, "DEFAULT_PATH", tmp_path / "config.yaml")
    monkeypatch.setattr(config, "LOCAL_PATH", tmp_path / "config.local.yaml")
    assert config.system_prompt(config.load_config(), "fallback") == "default"


def test_missing_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_PATH", tmp_path / "nope.yaml")
    monkeypatch.setattr(config, "LOCAL_PATH", tmp_path / "nope2.yaml")
    assert config.load_config() == {}


def test_bad_yaml_raises(tmp_path, monkeypatch):
    _write(tmp_path / "config.yaml", "just a string\n")
    monkeypatch.setattr(config, "DEFAULT_PATH", tmp_path / "config.yaml")
    monkeypatch.setattr(config, "LOCAL_PATH", tmp_path / "nope.yaml")
    with pytest.raises(ValueError):
        config.load_config()


def test_repo_config_parses():
    cfg = config.load_config()
    assert isinstance(cfg, dict)
    assert isinstance(config.system_prompt(cfg, ""), str)

def test_repo_path_prefers_config(monkeypatch):
    monkeypatch.setenv("HARNESS_REPO", "from_env")
    assert config.repo_path({"repo": "from_cfg"}) == "from_cfg"
    assert config.repo_path({}) == "from_env"