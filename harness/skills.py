import logging
from pathlib import Path

import yaml

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"
logger = logging.getLogger(__name__)


def _read_frontmatter(text):
    meta = {}
    body = text.strip()
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            loaded = yaml.safe_load(parts[1]) or {}
            if not isinstance(loaded, dict):
                raise ValueError("frontmatter must be a mapping")
            meta = loaded
            body = parts[2].strip()
    return meta, body


def discover(skills_dir):
    skills = []
    for p in sorted(Path(skills_dir).glob("*/SKILL.md")):
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            logger.warning("skip unreadable skill %s: %s", p, exc)
            continue
        try:
            meta, body = _read_frontmatter(text)
        except (yaml.YAMLError, ValueError) as exc:
            logger.warning("skip invalid skill metadata %s: %s", p, exc)
            continue
        name = p.parent.name
        declared = meta.get("name")
        if declared and str(declared) != name:
            logger.warning(
                "skill %s declares name %r; using directory name",
                p, declared,
            )
        description = meta.get("description") or ""
        if not isinstance(description, str):
            description = str(description)
        skills.append({
            "name": name,
            "description": description,
            "dir": p.parent,
            "path": p,
            "body": body,
        })
    return skills

def index_text(skills):
    return "\n".join(f"- {s['name']}: {s['description']}" for s in skills)
