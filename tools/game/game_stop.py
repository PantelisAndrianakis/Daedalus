import threading
from pathlib import Path

from .._jobs import gameTask

NAME: str = "game_stop"
DESCRIPTION: str = "Request graceful shutdown of a game launched in this chat, then verify exit. Force only if explicitly requested, as unsaved data can be lost."
PARAMETERS: dict = {
	"task_id": ("string", "Game ID returned by game_launch"),
	"force": ("boolean?", "Force-stop the owned game process tree, default false"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return gameTask(args["_session"], args["task_id"], True, args.get("force", False))
