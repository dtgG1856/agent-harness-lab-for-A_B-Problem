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