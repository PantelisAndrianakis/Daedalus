import threading
from pathlib import Path

from ._engine import detect

NAME: str = "detect_game_engine"
DESCRIPTION: str = "Identify a game project from root manifests and source markers."
PARAMETERS: dict = {
	"path": ("string", "Absolute project directory"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return f"{detect(path)} project at {path}"
