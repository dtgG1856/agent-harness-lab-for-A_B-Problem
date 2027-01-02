import json
import os
import time

import pytest
from harness import tools

@pytest.fixture
def repo(tmp_path):
    (tmp_path / "a.cpp").write_text("int x;\nint numcnt;\n", encoding="utf-8")
    return tmp_path

def test_read_file_range(repo):
    assert tools.read_file("a.cpp", 1, 2, root=str(repo)).startswith("1: int x;")

def test_grep_numcnt(repo):
    assert "a.cpp" in tools.grep("numcnt", root=str(repo))

def test_safe_escape(repo):
    with pytest.raises(ValueError):
        tools._safe("../etc/passwd", root=str(repo))

def test_missing_root():
    assert tools.dispatch("read_file", {"path": "a.cpp"}).startswith("ERROR:")

def test_root_override(tmp_path):
    (tmp_path / "b.cpp").write_text("int y;\n", encoding="utf-8")
    assert tools.dispatch("read_file", {"path": "b.cpp"}, root=str(tmp_path)).startswith("1: int y;")

def test_now_time():
    from datetime import datetime
    out = tools.dispatch("now_time", {})
    datetime.fromisoformat(out)
    utc = tools.dispatch("now_time", {"tz": "UTC"})
    assert datetime.fromisoformat(utc).utcoffset().total_seconds() == 0

def test_load_skill(tmp_path):
    d = tmp_path / "demo"; d.mkdir()
    (d / "SKILL.md").write_text("hello", encoding="utf-8")
    (d / "references").mkdir()
    (d / "references" / "api.md").write_text("api", encoding="utf-8")
    assert "hello" in tools.dispatch("load_skill", {"name": "demo"}, skills_dir=str(tmp_path))
    assert "api" in tools.dispatch("load_skill", {"name": "demo", "file": "references/api.md"}, skills_dir=str(tmp_path))
    assert tools.dispatch("load_skill", {"name": "demo", "file": "../x"}, skills_dir=str(tmp_path)).startswith("ERROR")
    assert tools.dispatch("load_skill", {"name": "nope"}, skills_dir=str(tmp_path)).startswith("ERROR")

def test_tetra_league(monkeypatch):
    import json
    from harness import tools

    class FakeResp:
        status_code = 200
        def json(self):
            return {"success": True,
                    "cache": {"cached_until": 9e9},
                    "data": {"rank": "X", "tr": 24194, "gamesplayed": 100,
                             "apm": 155.08, "pps": 2.76, "vs": 319.44}}

    def fake_get(url, **kw):
        assert "/summaries/league" in url
        return FakeResp()

    monkeypatch.setattr(tools.requests, "get", fake_get)
    tools._TETRA_CACHE.clear()
    out = tools.dispatch("tetra_league", {"user": "SomeUser"})
    data = json.loads(out)
    assert data["rank"] == "X" and data["user"] == "someuser"
    assert data["apm_x"] == "2.34"
    assert data["vs_x"] == "2.89"

def test_tetra_league_without_pps(monkeypatch):
    import json
    from harness import tools

    class FakeResp:
        status_code = 200
        def json(self):
            return {"success": True,
                    "cache": {"cached_until": 9e9},
                    "data": {"rank": "X+", "apm": 155.08, "vs": 319.44}}

    monkeypatch.setattr(tools.requests, "get", lambda url, **kw: FakeResp())
    tools._TETRA_CACHE.clear()
    data = json.loads(tools.dispatch("tetra_league", {"user": "NoPps"}))
    assert "apm_x" not in data
    assert "vs_x" not in data


def test_tetra_league_cache_uses_milliseconds(monkeypatch):
    clock = [1_800_000_000.0]
    until_ms = (clock[0] + 300) * 1000
    calls = []

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "success": True,
                "cache": {
                    "status": "miss",
                    "cached_at": (clock[0] - 5) * 1000,
                    "cached_until": until_ms,
                },
                "data": {
                    "rank": "X", "tr": 1, "apm": 100, "pps": 2, "vs": 100,
                },
            }

    def fake_get(url, **kwargs):
        calls.append(url)
        return FakeResp()

    monkeypatch.setattr(tools.requests, "get", fake_get)
    monkeypatch.setattr(tools.time, "time", lambda: clock[0])
    tools._TETRA_CACHE.clear()

    first = json.loads(tools.dispatch("tetra_league", {"user": "SomeUser"}))
    assert len(calls) == 1
    assert abs(tools._TETRA_CACHE["someuser"]["until"] - (clock[0] + 300)) < 0.01
    assert first["cache"]["cached_at"].endswith("+00:00")
    assert first["cache"]["cached_until"].endswith("+00:00")

    tools.dispatch("tetra_league", {"user": "SomeUser"})
    assert len(calls) == 1

    clock[0] += 301
    tools.dispatch("tetra_league", {"user": "SomeUser"})
    assert len(calls) == 2


def test_safe_file_access_does_not_follow_directory_symlinks(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("outside-access-secret\n", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    link = repo / "link"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlinks are not available in this environment")

    assert tools.read_file("link/secret.txt", root=str(repo)).startswith("ERROR:")
    assert tools.grep("outside-access-secret", path="link", root=str(repo)).startswith("ERROR:")
    assert "outside-access-secret" not in tools.grep(
        "outside-access-secret", root=str(repo))
