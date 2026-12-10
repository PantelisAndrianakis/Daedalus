import threading
from pathlib import Path

from .. import _skills

NAME: str = "skill_manage"
DESCRIPTION: str = "Save, change or delete a skill: a procedure written once and followed in later chats. After a multi-step job that worked and is likely to come up again, offer to save how it was done. Write the instructions as numbered steps with the exact commands, paths and checks, for a reader with none of this chat's context. The user reviews the text first."
PARAMETERS: dict = {
	"action": ("string", "save or delete"),
	"name": ("string", "Lowercase letters, digits and hyphens, for example release-build"),
	"description": ("string?", "For save: one sentence saying when to use the skill"),
	"instructions": ("string?", "For save: the procedure in Markdown"),
	"replace": ("boolean?", "For save: overwrite the skill of this name"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if args["action"] == "delete":
		_skills.delete(args["name"])
		return f"Deleted the skill {args['name']}."
	if args["action"] != "save":
		raise ValueError("Use save or delete.")
	_skills.save(args["name"], args.get("description", ""), args.get("instructions", ""), args.get("replace", False))
	return f"Saved the skill {args['name']}. It is listed with every later request."
