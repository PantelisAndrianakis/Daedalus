import threading
from pathlib import Path
from ._runner import execute

NAME: str = "build_project"
DESCRIPTION: str = "Detect the project build system, request command approval and build. Plain Python projects use compileall."
PARAMETERS: dict = {
	"path": ("string", "Absolute project root"),
	"system": ("string?", "Override detection: maven, gradle, ant, cmake, npm, cargo, go, dotnet, make, python, pytest or unittest"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
