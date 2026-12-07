import os
import re
import threading
from pathlib import Path

NAME: str = "create_tool"
DESCRIPTION: str = "Save a new Daedalus tool written in Python and load it at once, for a repeatable job no existing tool covers. The user reviews the code first. The code must define NAME (equal to name), a one-sentence DESCRIPTION, PARAMETERS as a literal dict mapping each parameter to (type, description) with type string, integer or boolean, suffixed with ? when optional, and exactly one def run(path, args, stop, snapshots) -> str. A parameter called path must be an absolute path and arrives in path as a pathlib.Path (otherwise path is None); args holds every argument; stop is a threading.Event to check in long loops; ignore snapshots. Import inside run, raise ValueError with a clear message for bad input and return a short text result. The tool is kept in tools/custom for later chats."
PARAMETERS: dict = {
	"name": ("string", "Lowercase tool name: letters, digits and underscores, starting with a letter"),
	"code": ("string", "Complete Python source of the tool file"),
	"replace": ("boolean?", "Overwrite an earlier tool of yours with this name"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from .. import coding_tools

	name: str = args["name"]
	if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
		raise ValueError("Use a lowercase name of letters, digits and underscores that starts with a letter.")
	folder: Path = Path(__file__).resolve().parent.parent / "custom"
	file: Path = folder / f"{name}.py"
	existing = coding_tools._PROGRAMS.get(name)
	if existing is not None and Path(existing.co_filename).parent != folder:
		raise ValueError(f"{name} is a built-in tool. Choose another name.")
	if (existing is not None or file.exists()) and not args.get("replace"):
		raise ValueError(f"You already made a tool called {name}. Pass replace true to overwrite it.")
	source: bytes = args["code"].replace("\r\n", "\n").encode("utf-8")
	# The approved source is what gets compiled and loaded; the file on disk is only for later starts.
	pending: Path = file.with_name(file.name + ".new")
	pending.write_bytes(source)
	try:
		coding_tools.register(file, source, replace=True)
	except Exception as error:
		pending.unlink(missing_ok=True)
		raise ValueError(f"Tool not saved: {error}") from error
	os.replace(pending, file)
	coding_tools.refreshCatalog()
	return f"Created {name} in {file}. It is loaded now: call it directly."
