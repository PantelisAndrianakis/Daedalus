"""Store local command templates and bind spoken values after parsing."""
import json
import re
from collections.abc import Callable
from pathlib import Path

from core.config import writeJson
from tools import _desktop

FILE: Path = Path.home() / ".daedalus" / "workflows.json"
REQUEST: re.Pattern = re.compile(r"^(?:/workflow\s+(save|delete|list|run)|(?:run workflow|list workflows)\b)", re.I)

def workflow(text: str, voice: bool, prompt: Callable, window: str, full: bool, browser: Callable | None) -> list[dict]:
	match = REQUEST.match(text)
	if not match:
		raise ValueError("Use /workflow list for saved commands.")
	action: str = (match[1] or text.split()[0]).casefold()
	body: str = text[match.end():].strip()
	if voice and action in ("save", "delete"):
		raise ValueError("Type workflow changes manually.")
	records: dict = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
	if not isinstance(records, dict) or not all(isinstance(value, str) for value in records.values()):
		raise ValueError("Invalid workflow file.")
	if action == "list":
		prompt("Saved workflows", "\n".join(sorted(records)) or "No saved workflows. Try /workflow save find = find on page then type {{input}}")
		return []
	parts: list[str] = re.split(r"\s+with\s+", body, maxsplit=1, flags=re.I) if action == "run" else body.split("=", 1)
	name: str = parts[0].strip().casefold()
	if not re.fullmatch(r"[\w -]{1,48}", name) or " with " in name:
		raise ValueError("Use a short workflow name without the word with.")
	if action != "save" and name not in records:
		raise ValueError("Unknown workflow. Try /workflow list.")
	if action == "delete":
		if prompt("Delete workflow?", name, "Delete"):
			del records[name]
			writeJson(FILE, records)
		return []
	if action == "save" and len(parts) != 2:
		raise ValueError("Use /workflow save name = command then command.")
	template: str = parts[1].strip() if action == "save" else records[name]
	calls: list[dict] = _desktop.localCommands(template, window, full and action == "run", browser)
	if not 1 <= len(calls) <= 12:
		raise ValueError("Use 1 to 12 recognized desktop commands.")
	value: str = parts[1].strip() if action == "run" and len(parts) == 2 else ""
	if action == "run" and ("{{input}}" in template) != bool(value):
		raise ValueError("Provide a value after with only for workflows with {{input}}.")
	for step in calls:
		args: dict = json.loads(step["arguments"])
		for field, literal in args.items():
			if not isinstance(literal, str) or "{{input}}" not in literal:
				continue
			if field not in ("text", "query") or args.get("action") == "navigate":
				raise ValueError("Use {{input}} only in typing or search terms.")
			args[field] = literal.replace("{{input}}", value)
		step["arguments"] = json.dumps(args, ensure_ascii=False)
	if action == "save":
		warning: str = "Replace" if name in records else "Save"
		if prompt(warning + " workflow?", name + "\n" + template + "\nTemplates are stored as plain text on this computer.", warning):
			records[name] = template
			FILE.parent.mkdir(parents=True, exist_ok=True)
			writeJson(FILE, records)
		return []
	if not prompt("Run workflow?", name + "\n" + template + "\nInput: " + value, "Run"):
		return []
	return calls
