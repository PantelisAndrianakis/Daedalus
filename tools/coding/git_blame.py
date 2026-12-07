import threading
from pathlib import Path
from .._git import inspectRepository

NAME: str = "git_blame"
DESCRIPTION: str = "Show the commit, author and date for a file or inclusive line range in Git HEAD."
PARAMETERS: dict = {
	"path": ("string", "Absolute tracked file"),
	"start": ("integer?", "First line, default 1"),
	"end": ("integer?", "Optional last line"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	start: int = args.get("start", 1)
	end: int | None = args.get("end")
	if start < 1 or (end is not None and end < start):
		raise ValueError("Invalid line range.")
	return inspectRepository(path.parent, ["--literal-pathspecs", "blame", "--no-textconv", "-L", f"{start},{end or ''}", "HEAD", "--", path.name], stop)
