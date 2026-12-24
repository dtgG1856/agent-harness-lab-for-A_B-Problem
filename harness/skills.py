from pathlib import Path
import yaml

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"

def discover(skills_dir):
    skills = []
    for p in Path(skills_dir).glob("*/SKILL.md"):
        text = p.read_text(encoding="utf-8")
        meta, body = {}, text.strip()
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) == 3:
                meta = yaml.safe_load(parts[1]) or {}
                body = parts[2].strip()
        skills.append({
            "name": meta.get("name") or p.parent.name,
            "description": meta.get("description") or "",
            "dir": p.parent,
            "path": p,
            "body": body,
        })
    return skills

def index_text(skills):
    return "\n".join(f"- {s['name']}: {s['description']}" for s in skills)