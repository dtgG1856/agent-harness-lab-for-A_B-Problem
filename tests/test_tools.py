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