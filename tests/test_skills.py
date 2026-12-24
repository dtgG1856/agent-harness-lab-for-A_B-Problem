from harness.skills import discover, index_text

def test_discover(tmp_path):
    d = tmp_path / "a-b-problem"
    d.mkdir()
    (d / "SKILL.md").write_text(
        "---\nname: a-b-problem\ndescription: test desc\n---\nbody\n", encoding="utf-8")
    s = discover(tmp_path)
    assert len(s) == 1 and s[0]["name"] == "a-b-problem"
    assert s[0]["description"] == "test desc"
    assert "body" in s[0]["body"]
    assert index_text(s) == "- a-b-problem: test desc"

def test_discover_no_frontmatter(tmp_path):
    d = tmp_path / "x"; d.mkdir()
    (d / "SKILL.md").write_text("plain", encoding="utf-8")
    assert discover(tmp_path)[0]["body"] == "plain"