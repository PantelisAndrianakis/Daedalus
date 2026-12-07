import threading
from pathlib import Path

NAME: str = "list_directory"
DESCRIPTION: str = "List immediate files and subfolders, including hidden entries."
PARAMETERS: dict = {
	"path": ("string", "Absolute directory path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	rows: list[str] = []
	for entry in path.iterdir():
		if len(rows) == 300:
			rows.append("[additional entries omitted]")
			break
		kind: str = "link" if entry.is_symlink() else "folder" if entry.is_dir() else "file"
		rows.append(kind + "  " + entry.name)
	return "\n".join(sorted(rows)) or "Empty directory."
