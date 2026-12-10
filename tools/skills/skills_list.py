import threading
from pathlib import Path

from .. import _skills

NAME: str = "skills_list"
DESCRIPTION: str = "List the saved skills: procedures kept for repeated jobs, each with the sentence saying when to use it. Load one with skill_view."
PARAMETERS: dict = {
	"query": ("string?", "Only skills whose name or description contains this text"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	query: str = args.get("query", "").casefold()
	return "\n".join(f"{name}: {description}" for name, description in _skills.catalog() if query in (name + " " + description).casefold()) or "No saved skills" + (" match." if query else ". Save one with skill_manage.")
