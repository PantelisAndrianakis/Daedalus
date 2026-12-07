import threading
from pathlib import Path

NAME: str = "grep"
DESCRIPTION: str = "Search UTF-8 files using a regular expression. Returns numbered lines."
PARAMETERS: dict = {
	"path": ("string", "Absolute directory"),
	"pattern": ("string", "Regular expression"),
	"glob": ("string?", "Relative file glob"),
	"context": ("integer?", "Lines around matches, 0 to 5"),
	"ignore_case": ("boolean?", "Ignore case"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import regex
	from .._walk import matches

	expression: regex.Pattern = regex.compile(args["pattern"], regex.I if args.get("ignore_case") else 0)
	return matches(path, args.get("glob", "*"), stop, expression, args.get("context", 0))
