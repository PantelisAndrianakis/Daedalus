"""Store local command templates and bind spoken values after parsing."""
import json
import re
from collections.abc import Callable
from pathlib import Path

from core.config import writeJson
from tools import _desktop

FILE: Path = Path.home() / ".daedalus" / "workflows.json"
REQUEST: re.Pattern = re.compile(r"^(?:/workflow\s+(save|delete|list|run)\b|(?:run workflow|list workflows|save workflow|delete workflow)\b)", re.I)
FIELD: re.Pattern = re.compile(r"\{\{([A-Za-z][A-Za-z0-9_]{0,31})\}\}")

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
	parts: list[str] = re.split(r"\s+(?:with\s+|(?=\{))", body, maxsplit=1, flags=re.I) if action == "run" else body.split("=", 1)
	if action == "save" and len(parts) == 1 and "[" in body:
		title, _, raw = body.partition("[")
		steps = json.loads("[" + raw)
		if not isinstance(steps, list) or not all(isinstance(step, str) and step.strip() for step in steps):
			raise ValueError("Use a JSON array of local command strings.")
		parts = [title, " then ".join(steps)]
	name: str = parts[0].strip().casefold()
	if voice and action == "run":
		name = name.rstrip(".!?")
		if name not in records:
			name = name.replace(" ", "-")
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
	fields: set[str] = set(FIELD.findall(template))
	if "{{" in FIELD.sub("", template) or "}}" in FIELD.sub("", template):
		raise ValueError("Use named placeholders such as {{section}}.")
	bindings: dict = {}
	if action == "run":
		if value.startswith("{"):
			bindings = json.loads(value)
		elif value and len(fields) == 1:
			bindings[next(iter(fields))] = value
		elif value and len(fields) > 1:
			for pair in re.split(r"\s+and\s+(?=\w+\s+is\s+)", value, flags=re.I):
				pieces: list[str] = re.split(r"\s+is\s+", pair, maxsplit=1, flags=re.I)
				if len(pieces) != 2 or pieces[0] in bindings:
					raise ValueError("Say each field once, for example section is Reports and heading is Overview.")
				bindings[pieces[0]] = pieces[1]
		elif value:
			raise ValueError("This workflow takes no input.")
		if not isinstance(bindings, dict) or set(bindings) != fields or any(not isinstance(item, str) or not item.strip() or not item.isprintable() for item in bindings.values()):
			raise ValueError("Provide exactly these nonempty inputs: " + ", ".join(sorted(fields)))
	for step in calls:
		args: dict = json.loads(step["arguments"])
		for field, literal in list(args.items()):
			if not isinstance(literal, str) or "{{" not in literal:
				continue
			if field not in ("text", "query", "button", "name") or args.get("action") == "navigate":
				raise ValueError("Inputs are limited to text, search terms and accessible control names.")
			if action == "run":
				args[field] = FIELD.sub(lambda match: bindings[match[1]], literal)
				if field == "button":
					args["name"] = args.pop("button")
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
