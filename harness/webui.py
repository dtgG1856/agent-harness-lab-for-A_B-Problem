"""Local WebUI for the agent harness.

Run:
    python -m harness.webui --port 8000
"""
from __future__ import annotations

import argparse
import json
import queue
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from harness.agent import DEFAULT_SYSTEM, run_agent
from harness.client import ModelClient
from harness.config import load_config, repo_path, system_prompt
from harness.skills import SKILLS_DIR, discover, index_text

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
DATA_DIR = ROOT / "data"
TODO_FILE = DATA_DIR / "todos.json"
EVAL_TASKS_DIR = ROOT / "eval" / "tasks"
EVAL_RUNS_DIR = ROOT / "runs" / "eval"

app = FastAPI(title="Personal Intelligence Lab", version="0.1.0")
_TODO_LOCK = threading.Lock()


class ChatRequest(BaseModel):
    message: str
    skills: list[str] | None = None
    max_steps: int = 12


class TodoCreate(BaseModel):
    text: str


class TodoUpdate(BaseModel):
    text: str | None = None
    done: bool | None = None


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


def _read_todos() -> list[dict[str, Any]]:
    if not TODO_FILE.exists():
        return []
    try:
        data = json.loads(TODO_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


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


@app.post("/api/chat")
def chat(req: ChatRequest):
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")
    selected = req.skills
    max_steps = max(1, min(req.max_steps, 30))

    events: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def emit(event: dict[str, Any]) -> None:
        events.put(_public_event(event))

    def worker() -> None:
        try:
            cfg = load_config()
            chosen = _selected_skills(selected)
            system = system_prompt(cfg, DEFAULT_SYSTEM)
            if chosen:
                system += (
                    "\n\n可用 skills：\n" + index_text(chosen) +
                    "\n需要时调用 load_skill(name) 加载 SKILL.md；参考资料用 "
                    "load_skill(name, file=\"references/xxx.md\")。"
                )
            client = ModelClient(cfg=cfg)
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
    with _TODO_LOCK:
        return _read_todos()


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
    with _TODO_LOCK:
        todos = _read_todos()
        todos.append(item)
        _write_todos(todos)
    return item


@app.patch("/api/todos/{todo_id}")
def update_todo(todo_id: str, req: TodoUpdate):
    if req.text is not None and not req.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")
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
    raise HTTPException(status_code=404, detail="todo not found")


@app.delete("/api/todos/{todo_id}")
def delete_todo(todo_id: str):
    with _TODO_LOCK:
        todos = _read_todos()
        remaining = [t for t in todos if t.get("id") != todo_id]
        if len(remaining) == len(todos):
            raise HTTPException(status_code=404, detail="todo not found")
        _write_todos(remaining)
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
