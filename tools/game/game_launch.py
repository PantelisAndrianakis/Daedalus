import threading
from pathlib import Path

from ._engine import detect
from ..coding_tools import Cancelled

NAME: str = "game_launch"
DESCRIPTION: str = "Launch the game directly as a tracked process. Auto-detect main.py, game.py or Godot. Use a built executable for Unity or Unreal. Returns game ID and PID."
PARAMETERS: dict = {
	"path": ("string", "Absolute project directory"),
	"executable": ("string?", "Absolute executable or Python script path"),
	"arguments": ("string?", "Additional arguments as a JSON array of strings"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	import shutil
	import sys
	from .._jobs import start

	engine: str = detect(path)
	extra: list = json.loads(args.get("arguments", "[]"))
	if not isinstance(extra, list) or any(not isinstance(value, str) or "\0" in value for value in extra):
		raise ValueError("Use a JSON array of arguments.")
	if args.get("executable"):
		file: Path = Path(args["executable"])
		if not file.is_absolute() or not file.is_file() or file.resolve() != file or file.suffix.lower() in (".bat", ".cmd"):
			raise ValueError("Supply an absolute executable or Python file, not a shell script or link.")
		command: list[str] = [str(file)]
		if file.suffix.lower() == ".py":
			command = [sys.executable, "-u", str(file)]
	elif engine in ("Python", "Pygame"):
		file = path / "main.py"
		if not file.exists():
			file = path / "game.py"
		if not file.is_file() or file.resolve() != file:
			raise ValueError("Provide the game's executable or script.")
		command = [sys.executable, "-u", str(file)]
	elif engine == "Godot" and shutil.which("godot"):
		command = [shutil.which("godot"), "--path", str(path)]
	else:
		raise ValueError("Specify a built executable. For browser games use browser_open on the running site.")
	if stop.is_set():
		raise Cancelled("Launch cancelled.")
	return start(args["_session"], path, command + extra)
