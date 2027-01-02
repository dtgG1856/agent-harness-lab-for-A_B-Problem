from harness.skills import discover, index_text
from harness.tools import load_skill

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


def test_discover_skips_invalid_metadata_and_uses_folder_name(tmp_path):
    good = tmp_path / "good"
    good.mkdir()
    (good / "SKILL.md").write_text(
        "---\nname: wrong-name\ndescription: still valid\n---\nbody\n",
        encoding="utf-8",
    )
    bad_yaml = tmp_path / "bad-yaml"
    bad_yaml.mkdir()
    (bad_yaml / "SKILL.md").write_text(
        "---\nname: [\n---\nbody\n", encoding="utf-8")
    bad_meta = tmp_path / "bad-meta"
    bad_meta.mkdir()
    (bad_meta / "SKILL.md").write_text(
        "---\n- not\n- a mapping\n---\nbody\n", encoding="utf-8")

    found = discover(tmp_path)
    assert [skill["name"] for skill in found] == ["good"]
    assert found[0]["description"] == "still valid"
    assert load_skill("good", skills_dir=str(tmp_path)).startswith("---")
