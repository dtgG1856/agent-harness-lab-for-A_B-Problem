import pytest
from harness import tools

@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "a.cpp").write_text("int x;\nint numcnt;\n", encoding="utf-8")
    monkeypatch.setattr(tools, "REPO", str(tmp_path))
    return tmp_path

def test_read_file_range(repo):
    assert tools.read_file("a.cpp", 1, 2).startswith("1: int x;")

def test_grep_numcnt(repo):
    assert "a.cpp" in tools.grep("numcnt")

def test_safe_escape(repo):
    with pytest.raises(ValueError):
        tools._safe("../etc/passwd")

def test_no_repo_guard(monkeypatch):
    monkeypatch.setattr(tools, "REPO", None)
    assert tools.dispatch("read_file", {"path": "a.cpp"}).startswith("ERROR: HARNESS_REPO")