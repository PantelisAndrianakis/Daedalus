import threading
from pathlib import Path

NAME: str = "project_index"
DESCRIPTION: str = "Refresh the persistent source index for a project. Skip unchanged files and remove stale entries."
PARAMETERS: dict = {
	"path": ("string", "Absolute project folder"),
	"offset": ("integer?", "First result, starting at zero"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ._index import refresh

	offset: int = args.get("offset", 0)
	if offset < 0:
		raise ValueError("Offset must be nonnegative.")
	found, status = refresh(path, stop)
	lines: list[str] = [status]
	for name in sorted(found)[offset:offset + 40]:
		lines.append(name + " | " + found[name].replace("\n", " ")[:105])
	return "\n".join(lines)
