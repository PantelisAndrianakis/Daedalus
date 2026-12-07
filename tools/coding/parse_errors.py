import threading
from pathlib import Path
from ._errors import summarize

NAME: str = "parse_errors"
DESCRIPTION: str = "Extract distinct compiler errors, traceback locations, test failures and optional warnings from a log or pasted text."
PARAMETERS: dict = {
	"path": ("string?", "Absolute compiler or test log, up to 64 MiB"),
	"text": ("string?", "Pasted output instead of path"),
	"warnings": ("boolean?", "Include warnings, default false"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if (path is None) == ("text" not in args):
		raise ValueError("Provide exactly one log path or text.")
	if path is not None:
		if not path.is_file() or path.stat().st_size > 67108864:
			raise ValueError("Expected a log file up to 64 MiB.")
		with path.open(encoding="utf-8-sig", errors="replace") as source:
			return summarize(source, stop, args.get("warnings", False))
	return summarize(args["text"].splitlines(), stop, args.get("warnings", False))
