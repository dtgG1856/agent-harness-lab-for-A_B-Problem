"""Local WebUI for the agent harness.

Run:
    python -m harness.webui --port 8000
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import threading
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from harness.agent import DEFAULT_SYSTEM, run_agent
from harness import config as config_module
from harness.client import ModelClient, PROVIDER_DEFAULTS, normalize_provider
from harness.config import load_config, repo_path, system_prompt
from harness.monitors import MonitorManager, MonitorStoreError
from harness.skills import SKILLS_DIR, discover, index_text

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
DATA_DIR = ROOT / "data"
TODO_FILE = DATA_DIR / "todos.json"
EVAL_TASKS_DIR = ROOT / "eval" / "tasks"
EVAL_RUNS_DIR = ROOT / "runs" / "eval"
MONITORS_FILE = DATA_DIR / "monitors.json"

_monitor_manager: MonitorManager | None = None


@asynccontextmanager
async def _lifespan(_app):
    if _monitor_manager is not None:
        _monitor_manager.start()
    try:
        yield
    finally:
        if _monitor_manager is not None:
            _monitor_manager.stop()


app = FastAPI(
    title="Personal Intelligence Lab",
    version="0.1.0",
    lifespan=_lifespan,
)
_TODO_LOCK = threading.Lock()
_CONFIG_LOCK = threading.Lock()
PROVIDERS = ("deepseek", "llamacpp")
API_KEY_ENV = {"deepseek": "DEEPSEEK_API_KEY", "llamacpp": "HARNESS_API_KEY"}
ENV_OVERRIDE_NAMES = (
    "HARNESS_PROVIDER",
    "HARNESS_BASE_URL",
    "HARNESS_MODEL",
    "HARNESS_API_KEY",
    "DEEPSEEK_API_KEY",
    "HARNESS_REPO",
)
API_KEY_MASK = "***已设置***"


class TodoStoreError(RuntimeError):
    pass


def _safe_config_error(exc) -> str:
    """Return a browser-safe description without YAML source snippets."""
    if isinstance(exc, yaml.YAMLError):
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            return (
                "配置 YAML 语法错误"
                f"（第 {mark.line + 1} 行，第 {mark.column + 1} 列）"
            )
        return "配置 YAML 语法错误"
    if isinstance(exc, ValueError):
        return "配置结构无效"
    if isinstance(exc, OSError):
        return "配置文件读取失败"
    return "配置读写失败"


def _load_config_safe():
    try:
        return load_config()
    except Exception as exc:
        raise RuntimeError(_safe_config_error(exc)) from exc


class ChatRequest(BaseModel):
    message: str
    skills: list[str] | None = None
    provider: str | None = None
    max_steps: int = 12


class TodoCreate(BaseModel):
    text: str


class TodoUpdate(BaseModel):
    text: str | None = None
    done: bool | None = None


class ProviderForm(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str | None = None


class ConfigForm(BaseModel):
    provider: str | None = None
    repo: str | None = None
    system_prompt: str | None = None
    providers: dict[str, ProviderForm] = Field(default_factory=dict)


class YamlForm(BaseModel):
    text: str


class MonitorCreate(BaseModel):
    name: str
    prompt: str
    interval_minutes: int = 60
    enabled: bool = True


class MonitorUpdate(BaseModel):
    name: str | None = None
    prompt: str | None = None
    interval_minutes: int | None = None
    enabled: bool | None = None


class ProviderGate:
    """Limit concurrent model runs: local Qwen is serial, cloud can overlap."""

    LIMITS = {"llamacpp": 1, "deepseek": 4}

    def __init__(self):
        self._lock = threading.Lock()
        self._semaphores: dict[str, threading.BoundedSemaphore] = {}

    def _semaphore(self, provider):
        key = provider or "llamacpp"
        with self._lock:
            sem = self._semaphores.get(key)
            if sem is None:
                sem = threading.BoundedSemaphore(self.LIMITS.get(key, 2))
                self._semaphores[key] = sem
            return sem

    @contextmanager
    def slot(self, provider):
        sem = self._semaphore(provider)
        sem.acquire()
        try:
            yield
        finally:
            sem.release()


MODEL_GATE = ProviderGate()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _all_skills() -> list[dict[str, Any]]:
    return [s for s in discover(SKILLS_DIR) if (s.get("description") or "").strip()]


def _selected_skills(names: list[str] | None) -> list[dict[str, Any]]:
    found = _all_skills()
    if names is None:
        return found
    wanted = set(names)
    return [s for s in found if s["name"] in wanted]


def _build_system(cfg, chosen):
    system = system_prompt(cfg, DEFAULT_SYSTEM)
    if chosen:
        system += (
            "\n\n可用 skills：\n" + index_text(chosen) +
            "\n需要时调用 load_skill(name) 加载 SKILL.md；参考资料用 "
            "load_skill(name, file=\"references/xxx.md\")。"
        )
    return system


def _run_monitor_job(monitor: dict[str, Any]) -> str:
    cfg = _load_config_safe()
    chosen = _all_skills()
    system = _build_system(cfg, chosen)
    client = ModelClient(cfg=cfg)
    root = repo_path(cfg)
    previous = (monitor.get("last_result") or "").strip()
    prompt = (
        f"这是自动监控任务「{monitor['name']}」。\n"
        f"当前时间：{datetime.now().astimezone().isoformat(timespec='seconds')}\n"
        f"仓库根目录：{root or '（未配置）'}\n"
        f"任务：{monitor['prompt']}\n"
        "\n执行要求：\n"
        "- 任务提到文件路径时，必须先使用 read_file 等工具读取实际内容，"
        "不能凭记忆或猜测；读取失败要在结果中明确说明。\n"
        "- 输出内容优先按任务说明；任务要求梳理/汇总时，"
        "即使没有变化也要给出完整结果。\n"
    )
    if previous:
        prompt += "\n上一次结果（仅供对比，不要直接复用）：\n" + previous[:6000] + "\n"
    else:
        prompt += "\n这是该任务第一次运行，没有历史结果；请读取必要数据并输出当前完整状态/基线。\n"
    with MODEL_GATE.slot(getattr(client, "provider", None)):
        result = run_agent(
            prompt,
            client,
            system=system,
            root=root,
            skills_dir=str(SKILLS_DIR) if chosen else None,
            max_steps=8,
        )
    final = (result.final or "").strip()
    if not final:
        raise RuntimeError("monitor run produced no final answer")
    return final[:20000]


_monitor_manager = MonitorManager(
    MONITORS_FILE,
    _run_monitor_job,
    poll_seconds=5.0,
    max_workers=4,
)


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: top-level must be a mapping")
    return data


def _write_yaml_mapping(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    tmp.replace(path)


def _iter_api_key_paths(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = path + (key,)
            if key == "api_key":
                yield child_path, child
            else:
                yield from _iter_api_key_paths(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _iter_api_key_paths(child, path + (index,))


def _get_path_value(value, path):
    current = value
    for part in path:
        if isinstance(current, list) and isinstance(part, int) and 0 <= part < len(current):
            current = current[part]
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _set_path_value(value, path, replacement):
    current = value
    for part in path[:-1]:
        if isinstance(current, list) and isinstance(part, int) and 0 <= part < len(current):
            current = current[part]
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return False
    last = path[-1]
    if isinstance(current, list) and isinstance(last, int) and 0 <= last < len(current):
        current[last] = replacement
        return True
    if isinstance(current, dict):
        current[last] = replacement
        return True
    return False


def _mask_api_keys(value):
    if isinstance(value, dict):
        return {
            key: (
                API_KEY_MASK
                if key == "api_key" and child not in (None, "")
                else _mask_api_keys(child)
            )
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_mask_api_keys(item) for item in value]
    return value


def _restore_api_keys(data, existing):
    for path, value in list(_iter_api_key_paths(data)):
        label = ".".join(str(part) for part in path)
        if value == API_KEY_MASK:
            old = _get_path_value(existing, path)
            if old in (None, ""):
                raise ValueError(
                    f"masked API key at {label} has no existing value; "
                    "set API keys in the form")
            if not _set_path_value(data, path, old):
                raise ValueError(f"cannot restore API key at {label}")
        elif value not in (None, ""):
            raise ValueError(
                "new or changed API keys must be set in the form, not in YAML")


def _provider_form_values(cfg, provider):
    c = cfg.get("client") or {}
    raw_providers = cfg.get("providers") or {}
    profile = {}
    if isinstance(raw_providers, dict):
        for name, value in raw_providers.items():
            if isinstance(value, dict) and normalize_provider(name) == provider:
                profile = value
    profile = profile if isinstance(profile, dict) else {}
    flat_provider = normalize_provider(c.get("provider") or "llamacpp")
    same_as_flat = provider == flat_provider
    env_key = os.environ.get(API_KEY_ENV[provider])
    configured_key = profile.get("api_key")
    if not configured_key and same_as_flat:
        configured_key = c.get("api_key")
    return {
        "base_url": (
            profile.get("base_url")
            or (c.get("base_url") if same_as_flat else None)
            or PROVIDER_DEFAULTS[provider]["base_url"]
        ),
        "model": (
            profile.get("model")
            or (c.get("model") if same_as_flat else None)
            or PROVIDER_DEFAULTS[provider]["model"]
        ),
        "api_key_set": bool(configured_key or env_key),
        "api_key_from_env": bool(env_key),
    }


def _env_overrides():
    return [name for name in ENV_OVERRIDE_NAMES if os.environ.get(name)]


def _config_payload():
    cfg = load_config()
    c = cfg.get("client") or {}
    return {
        "provider": normalize_provider(c.get("provider") or "llamacpp"),
        "repo": cfg.get("repo") or "",
        "system_prompt": (cfg.get("agent") or {}).get("system_prompt") or "",
        "providers": {
            provider: _provider_form_values(cfg, provider)
            for provider in PROVIDERS
        },
        "env_overrides": _env_overrides(),
        "target": "config.local.yaml",
        "api_key_mask": API_KEY_MASK,
    }


def _ensure_mapping(container, key):
    value = container.get(key)
    if not isinstance(value, dict):
        value = {}
        container[key] = value
    return value


def _save_config_form(req: ConfigForm):
    local = _load_yaml_mapping(config_module.LOCAL_PATH)
    effective = load_config()
    effective_client = effective.get("client") or {}
    effective_provider = normalize_provider(
        effective_client.get("provider") or "llamacpp")
    local_client = local.get("client") if isinstance(local.get("client"), dict) else {}
    local_provider = normalize_provider(
        local_client.get("provider") or effective_provider)
    selected = normalize_provider(req.provider or effective_provider)

    local_providers = _ensure_mapping(local, "providers")
    # Normalize legacy profile names such as providers.llama.
    for name in list(local_providers):
        canonical = normalize_provider(name)
        if canonical == name:
            continue
        profile = local_providers.pop(name)
        if not isinstance(profile, dict):
            continue
        existing = local_providers.get(canonical)
        if not isinstance(existing, dict):
            local_providers[canonical] = profile
        else:
            for profile_key, profile_value in profile.items():
                existing.setdefault(profile_key, profile_value)

    # Preserve flat local settings for every provider name, including
    # hand-edited/unsupported ones, before the form rewrites the client section.
    for field in ("base_url", "model", "api_key"):
        value = local_client.get(field)
        if value:
            profile = _ensure_mapping(local_providers, local_provider)
            profile.setdefault(field, value)
    for key in ("provider", "base_url", "model", "api_key"):
        local_client.pop(key, None)
    local_client["provider"] = selected
    local["client"] = local_client

    if req.repo is not None:
        if req.repo:
            local["repo"] = req.repo
        else:
            local.pop("repo", None)
    if req.system_prompt is not None:
        _ensure_mapping(local, "agent")["system_prompt"] = req.system_prompt

    for provider, form in req.providers.items():
        if provider not in PROVIDERS:
            continue
        profile = _ensure_mapping(local_providers, provider)
        profile["base_url"] = form.base_url.strip()
        profile["model"] = form.model.strip()

    for provider, form in req.providers.items():
        if provider not in PROVIDERS:
            continue
        key = (form.api_key or "").strip()
        if key and key not in ("***", "••••", API_KEY_MASK):
            profile = _ensure_mapping(local_providers, provider)
            profile["api_key"] = key

    if not local_providers:
        local.pop("providers", None)
    _write_yaml_mapping(config_module.LOCAL_PATH, local)


def _read_todos() -> list[dict[str, Any]]:
    if not TODO_FILE.exists():
        return []
    try:
        data = json.loads(TODO_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TodoStoreError(
            f"cannot read {TODO_FILE.name}; refusing to overwrite it: {exc}"
        ) from exc
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise TodoStoreError(
            f"{TODO_FILE.name} must contain a JSON array of objects"
        )
    return data


def _write_todos(todos: list[dict[str, Any]]) -> None:
    TODO_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = TODO_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(todos, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(TODO_FILE)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _public_event(event: dict[str, Any]) -> dict[str, Any]:
    """Keep the event stream useful without shipping full LLM request bodies."""
    if event.get("event") == "llm_request":
        return {"event": "llm_request", "step": event.get("step"),
                "tools": event.get("tools")}
    return event


def _gpu_sample() -> dict[str, Any]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"available": False, "error": "nvidia-smi not found"}
    try:
        proc = subprocess.run(
            [
                exe,
                "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "error": str(exc)}
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if proc.returncode != 0 or not lines:
        detail = (proc.stderr or proc.stdout or "no output").strip()
        return {"available": False, "error": detail[:200]}
    fields = [field.strip() for field in lines[0].split(",")]
    if len(fields) < 5:
        return {"available": False, "error": "unexpected nvidia-smi output"}
    try:
        name = fields[0]
        total_mib, used_mib, util, temp = (float(value) for value in fields[1:5])
    except ValueError:
        return {"available": False, "error": "unexpected nvidia-smi values"}
    return {
        "available": True,
        "name": name,
        "vram_percent": round(used_mib / total_mib * 100, 1) if total_mib else None,
        "vram_used_gb": round(used_mib / 1024, 2),
        "vram_total_gb": round(total_mib / 1024, 2),
        "util_percent": round(util, 1),
        "temp_c": round(temp, 1),
    }


def _system_sample() -> dict[str, Any]:
    memory = psutil.virtual_memory()
    return {
        "ts": time.time(),
        "cpu": {
            "percent": round(psutil.cpu_percent(interval=0.1), 1),
            "count": psutil.cpu_count(logical=True),
        },
        "memory": {
            "percent": round(memory.percent, 1),
            "used_gb": round(memory.used / 1024**3, 2),
            "total_gb": round(memory.total / 1024**3, 2),
        },
        "gpu": _gpu_sample(),
    }


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/system")
def system_info():
    return _system_sample()


@app.get("/api/skills")
def list_skills():
    return [{"name": s["name"], "description": s["description"]}
            for s in _all_skills()]


@app.get("/api/skills/{name}")
def get_skill(name: str):
    for s in _all_skills():
        if s["name"] == name:
            return {"name": s["name"], "description": s["description"],
                    "body": s["body"]}
    raise HTTPException(status_code=404, detail="skill not found")


@app.get("/api/config")
def get_config():
    try:
        return _config_payload()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=_safe_config_error(exc)) from exc


@app.put("/api/config")
def put_config(req: ConfigForm):
    provider = normalize_provider(req.provider) if req.provider is not None else None
    if provider is not None and provider not in PROVIDERS:
        raise HTTPException(status_code=400, detail="unsupported provider")
    for provider in req.providers:
        if provider not in PROVIDERS:
            raise HTTPException(status_code=400, detail=f"unsupported provider: {provider}")
    try:
        with _CONFIG_LOCK:
            _save_config_form(req)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=_safe_config_error(exc)) from exc
    return _config_payload()


@app.get("/api/config/yaml")
def get_config_yaml():
    path = config_module.LOCAL_PATH
    if not path.exists():
        return {
            "text": "",
            "file": "config.local.yaml",
            "api_key_mask": API_KEY_MASK,
        }
    try:
        data = _load_yaml_mapping(path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=_safe_config_error(exc)) from exc
    return {
        "text": yaml.safe_dump(
            _mask_api_keys(data), allow_unicode=True, sort_keys=False),
        "file": "config.local.yaml",
        "api_key_mask": API_KEY_MASK,
    }


@app.put("/api/config/yaml")
def put_config_yaml(req: YamlForm):
    try:
        data = yaml.safe_load(req.text) or {}
    except yaml.YAMLError as exc:
        raise HTTPException(status_code=400, detail=_safe_config_error(exc)) from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="top-level must be a mapping")
    with _CONFIG_LOCK:
        existing_invalid = False
        try:
            existing = _load_yaml_mapping(config_module.LOCAL_PATH)
        except Exception:
            existing = {}
            existing_invalid = True
        try:
            _restore_api_keys(data, existing)
        except ValueError as exc:
            detail = str(exc)
            if existing_invalid:
                detail += (
                    "；本地配置当前无法解析，无法还原掩码中的 key。"
                    "请先用不带掩码的完整 YAML 修复语法，再通过表单填写 API key。"
                )
            raise HTTPException(status_code=400, detail=detail) from exc
        _write_yaml_mapping(config_module.LOCAL_PATH, data)
    return _config_payload()


@app.get("/api/monitors")
def list_monitors():
    try:
        return _monitor_manager.list()
    except MonitorStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/monitors")
def create_monitor(req: MonitorCreate):
    try:
        return _monitor_manager.create(
            req.name, req.prompt, req.interval_minutes, req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MonitorStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.patch("/api/monitors/{monitor_id}")
def update_monitor(monitor_id: str, req: MonitorUpdate):
    changes = {}
    for field in ("name", "prompt", "interval_minutes", "enabled"):
        value = getattr(req, field)
        if value is not None:
            changes[field] = value
    try:
        return _monitor_manager.update(monitor_id, **changes)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="monitor not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MonitorStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.delete("/api/monitors/{monitor_id}")
def delete_monitor(monitor_id: str):
    try:
        _monitor_manager.delete(monitor_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="monitor not found") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except MonitorStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"ok": True}


@app.post("/api/monitors/{monitor_id}/run")
def run_monitor(monitor_id: str):
    try:
        started = _monitor_manager.run_now(monitor_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="monitor not found") from exc
    except MonitorStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if not started:
        raise HTTPException(status_code=409, detail="monitor is already running")
    return {"ok": True}


@app.post("/api/chat")
def chat(req: ChatRequest):
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")
    provider = normalize_provider(req.provider) if req.provider else None
    if provider is not None and provider not in PROVIDERS:
        raise HTTPException(status_code=400, detail="unsupported provider")
    selected = req.skills
    max_steps = max(1, min(req.max_steps, 30))

    events: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def emit(event: dict[str, Any]) -> None:
        events.put(_public_event(event))

    def worker() -> None:
        try:
            cfg = _load_config_safe()
            chosen = _selected_skills(selected)
            system = _build_system(cfg, chosen)
            client = ModelClient(provider=provider, cfg=cfg)
            with MODEL_GATE.slot(getattr(client, "provider", None)):
                run_agent(
                    message,
                    client,
                    system=system,
                    root=repo_path(cfg),
                    skills_dir=str(SKILLS_DIR) if chosen else None,
                    disabled_tools=None if chosen else {"load_skill"},
                    emit=emit,
                    max_steps=max_steps,
                )
        except Exception as exc:  # noqa: BLE001 - surface to the browser as an SSE event
            events.put({"event": "error", "message": str(exc)})
        finally:
            events.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def stream():
        while True:
            event = events.get()
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/todos")
def list_todos():
    try:
        with _TODO_LOCK:
            return _read_todos()
    except TodoStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/todos")
def add_todo(req: TodoCreate):
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")
    now = _now()
    item = {
        "id": uuid.uuid4().hex[:12],
        "text": text,
        "done": False,
        "created_at": now,
        "updated_at": now,
    }
    try:
        with _TODO_LOCK:
            todos = _read_todos()
            todos.append(item)
            _write_todos(todos)
    except TodoStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return item


@app.patch("/api/todos/{todo_id}")
def update_todo(todo_id: str, req: TodoUpdate):
    if req.text is not None and not req.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")
    try:
        with _TODO_LOCK:
            todos = _read_todos()
            for item in todos:
                if item.get("id") == todo_id:
                    if req.text is not None:
                        item["text"] = req.text.strip()
                    if req.done is not None:
                        item["done"] = bool(req.done)
                    item["updated_at"] = _now()
                    _write_todos(todos)
                    return item
    except TodoStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    raise HTTPException(status_code=404, detail="todo not found")


@app.delete("/api/todos/{todo_id}")
def delete_todo(todo_id: str):
    try:
        with _TODO_LOCK:
            todos = _read_todos()
            remaining = [t for t in todos if t.get("id") != todo_id]
            if len(remaining) == len(todos):
                raise HTTPException(status_code=404, detail="todo not found")
            _write_todos(remaining)
    except TodoStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"ok": True}


@app.get("/api/eval/tasks")
def list_eval_tasks():
    files = []
    if EVAL_TASKS_DIR.exists():
        for path in sorted(EVAL_TASKS_DIR.glob("*.jsonl")):
            rows = _read_jsonl(path)
            tasks = [
                {k: row.get(k) for k in ("id", "batch", "skill", "prompt")}
                for row in rows
            ]
            files.append({"file": path.name, "count": len(tasks), "tasks": tasks})
    return files


def _eval_rows() -> list[dict[str, Any]]:
    rows = []
    if not EVAL_RUNS_DIR.exists():
        return rows
    dirs = [p for p in EVAL_RUNS_DIR.iterdir() if p.is_dir()]
    dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for run_dir in dirs[:50]:
        records = _read_jsonl(run_dir / "results.jsonl")
        groups: dict[str, list[dict[str, Any]]] = {}
        for record in records:
            groups.setdefault(record.get("batch", "default"), []).append(record)
        for batch, items in groups.items():
            n = len(items)
            if not n:
                continue
            first = items[0]
            expected = [r for r in items if r.get("skill")]
            rows.append({
                "run": run_dir.name,
                "batch": batch,
                "provider": first.get("provider"),
                "model": first.get("model"),
                "condition": first.get("condition"),
                "tasks": n,
                "pass": sum(1 for r in items if r.get("passed")),
                "skill_loaded": sum(1 for r in expected if r.get("skill_loaded")),
                "expected_skill": len(expected),
                "avg_steps": round(sum(r.get("steps") or 0 for r in items) / n, 2),
                "avg_prompt_tokens": round(
                    sum(r.get("prompt_tokens") or 0 for r in items) / n),
                "avg_completion_tokens": round(
                    sum(r.get("completion_tokens") or 0 for r in items) / n),
                "disabled_tools": sorted(first.get("disabled_tools") or []),
            })
    return rows


@app.get("/api/eval/runs")
def list_eval_runs():
    return _eval_rows()


@app.get("/api/eval/runs/{run_id}")
def get_eval_run(run_id: str):
    base = EVAL_RUNS_DIR.resolve()
    run_dir = (base / run_id).resolve()
    if run_dir.parent != base or not run_dir.is_dir():
        raise HTTPException(status_code=404, detail="eval run not found")
    return {"run": run_id, "records": _read_jsonl(run_dir / "results.jsonl")}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the harness WebUI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
