"""读取配置：config.yaml（默认，提交）+ config.local.yaml（个人，gitignore）。"""
import pathlib

import yaml
import os

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "config.yaml"
LOCAL_PATH = ROOT / "config.local.yaml"


def _load(path) -> dict:
    p = pathlib.Path(path)
    if not p.exists():
        return {}
    with p.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top-level must be a mapping")
    return data


def _merge(base: dict, override: dict) -> dict:
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load_config(path: str | None = None) -> dict:
    """不传 path：默认 + 本地覆盖；传 path：只读该文件。"""
    if path:
        return _load(path)
    return _merge(_load(DEFAULT_PATH), _load(LOCAL_PATH))


def system_prompt(cfg: dict, fallback: str) -> str:
    return (cfg.get("agent") or {}).get("system_prompt") or fallback

def repo_path(cfg: dict) -> str | None:
    return cfg.get("repo") or os.environ.get("HARNESS_REPO")