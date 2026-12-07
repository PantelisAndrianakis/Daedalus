import threading
from pathlib import Path

from .._jobs import gameTask

NAME: str = "game_logs"
DESCRIPTION: str = "Read running game status and console tail, or the tail of an engine log file."
PARAMETERS: dict = {
	"task_id": ("string?", "Game ID returned by game_launch"),
	"path": ("string?", "Absolute engine log file instead of task ID"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if bool(path) == bool(args.get("task_id")):
		raise ValueError("Provide one game ID or one log file.")
	if path:
		if not path.is_file():
			raise ValueError("Expected a log file.")
		with path.open("rb") as stream:
			stream.seek(max(0, path.stat().st_size - 16000))
			return stream.read(16000).decode("utf-8", "replace")
	return gameTask(args["_session"], args["task_id"], False)
