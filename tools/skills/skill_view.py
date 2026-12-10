import threading
from pathlib import Path

from .. import _skills

NAME: str = "skill_view"
DESCRIPTION: str = "Load a saved skill and follow it: the full instructions of a procedure the user keeps for a repeated job. Call it before starting work that matches a saved skill."
PARAMETERS: dict = {
	"name": ("string", "Skill name from the saved skills list"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	description, body = _skills.read(args["name"])
	folder: Path = _skills.ROOT / args["name"]
	extras: list[str] = sorted(file.relative_to(folder).as_posix() for file in folder.rglob("*") if file.is_file() and file.name != "SKILL.md")[:40]
	return f"Skill {args['name']}: {description}\n\n{body}" + (f"\n\nFiles of this skill in {folder}: " + ", ".join(extras) if extras else "")
