"""Persistent periodic monitors and their background scheduler.

The scheduler is intentionally small:

- definitions and last results live in a JSON file;
- each due monitor runs through a thread pool;
- the Agent/model concurrency policy is supplied by the caller via run_job;
- the scheduler never treats a corrupt store as an empty store.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)


class MonitorStoreError(RuntimeError):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _timestamp(value) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return None


class MonitorManager:
    def __init__(
        self,
        path: str | Path,
        run_job: Callable[[dict[str, Any]], str],
        *,
        poll_seconds: float = 5.0,
        max_workers: int = 4,
    ):
        self.path = Path(path)
        self.run_job = run_job
        self.poll_seconds = poll_seconds
        self._lock = threading.RLock()
        self._running: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="monitor")

    # ---------- persistence ----------
    def _read_locked(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MonitorStoreError(
                f"cannot read {self.path.name}; refusing to overwrite it: {exc}"
            ) from exc
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise MonitorStoreError(
                f"{self.path.name} must contain a JSON array of objects"
            )
        return data

    def _write_locked(self, monitors: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(monitors, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    @staticmethod
    def _validate_name(name: Any) -> str:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name is required")
        name = name.strip()
        if len(name) > 100:
            raise ValueError("name is too long")
        return name

    @staticmethod
    def _validate_prompt(prompt: Any) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt is required")
        if len(prompt) > 20000:
            raise ValueError("prompt is too long")
        return prompt.strip()

    @staticmethod
    def _validate_interval(interval: Any) -> int:
        if isinstance(interval, bool) or not isinstance(interval, int):
            raise ValueError("interval_minutes must be an integer")
        if not 1 <= interval <= 10080:
            raise ValueError("interval_minutes must be between 1 and 10080")
        return interval

    # ---------- CRUD ----------
    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            monitors = self._read_locked()
            return [
                {**monitor, "running": monitor.get("id") in self._running}
                for monitor in monitors
            ]

    def create(
        self,
        name: str,
        prompt: str,
        interval_minutes: int = 60,
        enabled: bool = True,
    ) -> dict[str, Any]:
        name = self._validate_name(name)
        prompt = self._validate_prompt(prompt)
        interval_minutes = self._validate_interval(interval_minutes)
        now = _now_iso()
        monitor = {
            "id": uuid.uuid4().hex[:12],
            "name": name,
            "prompt": prompt,
            "interval_minutes": interval_minutes,
            "enabled": bool(enabled),
            "created_at": now,
            "updated_at": now,
            "last_run_at": None,
            "last_status": None,
            "last_result": None,
            "last_error": None,
        }
        with self._lock:
            monitors = self._read_locked()
            monitors.append(monitor)
            self._write_locked(monitors)
        return {**monitor, "running": False}

    def update(self, monitor_id: str, **changes) -> dict[str, Any]:
        with self._lock:
            monitors = self._read_locked()
            monitor = next(
                (item for item in monitors if item.get("id") == monitor_id), None)
            if monitor is None:
                raise KeyError(monitor_id)
            if changes.get("name") is not None:
                monitor["name"] = self._validate_name(changes["name"])
            if changes.get("prompt") is not None:
                monitor["prompt"] = self._validate_prompt(changes["prompt"])
            if changes.get("interval_minutes") is not None:
                monitor["interval_minutes"] = self._validate_interval(
                    changes["interval_minutes"])
            if changes.get("enabled") is not None:
                monitor["enabled"] = bool(changes["enabled"])
            monitor["updated_at"] = _now_iso()
            self._write_locked(monitors)
            return {**monitor, "running": monitor_id in self._running}

    def delete(self, monitor_id: str) -> None:
        with self._lock:
            if monitor_id in self._running:
                raise RuntimeError("monitor is running")
            monitors = self._read_locked()
            remaining = [item for item in monitors if item.get("id") != monitor_id]
            if len(remaining) == len(monitors):
                raise KeyError(monitor_id)
            self._write_locked(remaining)

    def run_now(self, monitor_id: str) -> bool:
        with self._lock:
            monitors = self._read_locked()
            if not any(item.get("id") == monitor_id for item in monitors):
                raise KeyError(monitor_id)
            if monitor_id in self._running:
                return False
            self._running.add(monitor_id)
        try:
            self._executor.submit(self._run, monitor_id)
        except Exception:
            with self._lock:
                self._running.discard(monitor_id)
            raise
        return True

    # ---------- scheduler ----------
    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop, name="monitor-scheduler", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            thread = self._thread
            self._thread = None
            self._stop.set()
        if thread is not None:
            thread.join(timeout=5)
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:
                logger.exception("monitor scheduler tick failed")
            if self._stop.wait(self.poll_seconds):
                break

    def _tick(self) -> None:
        now = time.time()
        due: list[str] = []
        with self._lock:
            for monitor in self._read_locked():
                monitor_id = monitor.get("id")
                if not monitor_id or monitor_id in self._running:
                    continue
                if not monitor.get("enabled"):
                    continue
                interval = monitor.get("interval_minutes")
                if not isinstance(interval, (int, float)) or interval <= 0:
                    continue
                last = _timestamp(monitor.get("last_run_at"))
                if last is not None and now - last < interval * 60:
                    continue
                self._running.add(monitor_id)
                due.append(monitor_id)
        for monitor_id in due:
            try:
                self._executor.submit(self._run, monitor_id)
            except Exception:
                with self._lock:
                    self._running.discard(monitor_id)
                raise

    def _run(self, monitor_id: str) -> None:
        try:
            with self._lock:
                monitors = self._read_locked()
                snapshot = next(
                    (dict(item) for item in monitors if item.get("id") == monitor_id),
                    None,
                )
            if snapshot is None:
                return
            try:
                result = self.run_job(snapshot)
                if not isinstance(result, str):
                    result = str(result)
                status = "ok"
                error = None
                result = result[:20000]
            except Exception as exc:
                status = "error"
                error = str(exc)[:4000]
                result = None
            with self._lock:
                monitors = self._read_locked()
                for monitor in monitors:
                    if monitor.get("id") == monitor_id:
                        monitor["last_run_at"] = _now_iso()
                        monitor["last_status"] = status
                        monitor["last_result"] = result
                        monitor["last_error"] = error
                        self._write_locked(monitors)
                        break
        except Exception:
            logger.exception("monitor run failed while persisting state")
        finally:
            with self._lock:
                self._running.discard(monitor_id)
