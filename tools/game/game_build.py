import threading
from pathlib import Path

from ._engine import detect

NAME: str = "game_build"
DESCRIPTION: str = "Run a game build. Defaults to the project build system, Python bytecode check or Godot headless import. Use command for packaging, Unity or Unreal."
PARAMETERS: dict = {
	"path": ("string", "Absolute project directory"),
	"command": ("string?", "Explicit project build command for the OS shell. Required for custom builds and engine exports."),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ..coding._runner import execute
	from ..tasks.run_command import run as runCommand
	from ..coding_tools import Cancelled, WINDOWS

	engine: str = detect(path)
	command: str = args.get("command", "").strip()
	if not command:
		if engine in ("Unity", "Unreal"):
			raise ValueError("Provide this project's engine build command and target.")
		if engine != "Godot":
			return execute(NAME, path, args, stop, snapshots)
		command = "godot --headless --path . --import"
		if not args["_approve"](NAME, f"{path}\n\n{command}"):
			raise Cancelled("Import declined.")
	if stop.is_set():
		raise Cancelled("Build cancelled.")
	if WINDOWS:
		command += "\nif (-not $?) { exit 1 }; if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }"
	return runCommand(path, {"command": command}, stop, snapshots)
