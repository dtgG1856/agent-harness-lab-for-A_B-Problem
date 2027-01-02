import json
import time

import pytest

from harness.monitors import MonitorManager, MonitorStoreError


def test_monitor_crud_and_validation(tmp_path):
    manager = MonitorManager(tmp_path / "monitors.json", lambda m: "ok",
                              poll_seconds=0.01, max_workers=2)
    try:
        created = manager.create("天气", "检查明天是否下雨", 15, True)
        assert created["name"] == "天气"
        assert created["enabled"] is True
        assert manager.list()[0]["running"] is False

        updated = manager.update(created["id"], enabled=False,
                                 interval_minutes=30, name="北京天气",
                                 prompt="检查一周天气")
        assert updated["enabled"] is False
        assert updated["interval_minutes"] == 30
        assert updated["name"] == "北京天气"
        assert updated["prompt"] == "检查一周天气"

        manager.delete(created["id"])
        assert manager.list() == []
        with pytest.raises(KeyError):
            manager.delete(created["id"])
        with pytest.raises(ValueError):
            manager.create("", "x")
        with pytest.raises(ValueError):
            manager.create("x", "y", 0)
    finally:
        manager.stop()


def test_monitor_scheduler_runs_and_persists(tmp_path):
    calls = []

    def run_job(monitor):
        calls.append(monitor["id"])
        return f"result:{monitor['name']}"

    manager = MonitorManager(tmp_path / "monitors.json", run_job,
                              poll_seconds=0.01, max_workers=2)
    try:
        monitor = manager.create("天气", "检查天气", 1, True)
        manager.start()
        deadline = time.time() + 3
        while time.time() < deadline:
            current = manager.list()[0]
            if current["last_status"] == "ok":
                break
            time.sleep(0.02)
        current = manager.list()[0]
        assert calls == [monitor["id"]]
        assert current["last_result"] == "result:天气"
        assert current["last_status"] == "ok"
        assert current["last_run_at"]
    finally:
        manager.stop()


def test_monitor_failure_is_recorded(tmp_path):
    def run_job(monitor):
        raise RuntimeError("boom")

    manager = MonitorManager(tmp_path / "monitors.json", run_job,
                              poll_seconds=0.01, max_workers=2)
    try:
        monitor = manager.create("失败", "会失败", 1, True)
        assert manager.run_now(monitor["id"]) is True
        deadline = time.time() + 3
        while time.time() < deadline:
            current = manager.list()[0]
            if current["last_status"]:
                break
            time.sleep(0.02)
        current = manager.list()[0]
        assert current["last_status"] == "error"
        assert current["last_error"] == "boom"
    finally:
        manager.stop()


def test_corrupt_store_is_not_silently_overwritten(tmp_path):
    path = tmp_path / "monitors.json"
    path.write_text("{ broken", encoding="utf-8")
    manager = MonitorManager(path, lambda m: "ok",
                              poll_seconds=0.01, max_workers=2)
    try:
        with pytest.raises(MonitorStoreError):
            manager.list()
        assert path.read_text(encoding="utf-8") == "{ broken"
    finally:
        manager.stop()
