import threading
from pathlib import Path
import codecs
import keyword

from ..coding_tools import Cancelled
from ._history import State, apply, capture

NAME: str = "rename_symbol"
DESCRIPTION: str = "Resolve a Python symbol at a source position with Jedi and preview a project-wide rename. Review dynamic references and name collisions manually."
PARAMETERS: dict = {
	"path": ("string", "Absolute Python source file"),
	"line": ("integer", "One-based line"),
	"column": ("integer", "One-based character in the identifier"),
	"new": ("string", "New Python identifier"),
	"root": ("string?", "Absolute project root, defaults to file parent"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import jedi

	root: Path = Path(args.get("root", path.parent))
	new: str = args["new"]
	if not root.is_absolute() or root.resolve() != root or not path.is_relative_to(root) or not root.is_dir() or path.suffix != ".py":
		raise ValueError("Provide a Python source file within a resolved project root.")
	if not new.isidentifier() or len(new) > 255 or keyword.iskeyword(new) or args["line"] < 1 or args["column"] < 1:
		raise ValueError("Provide a valid identifier and positive line and column.")

	project: jedi.Project = jedi.Project(str(root), smart_sys_path=False, added_sys_path=[str(root)])
	script: jedi.Script = jedi.Script(path=path, project=project)
	positions: dict[Path, set[tuple[int, int, str]]] = {}
	for reference in script.get_references(args["line"], args["column"] - 1, include_builtins=False):
		if stop.is_set():
			raise Cancelled("Stopped.")
		file: Path | None = reference.module_path
		if file is None or not file.is_relative_to(root) or file.suffix != ".py" or reference.type == "module":
			raise ValueError("Module renames and references outside this Python project are unsupported.")
		positions.setdefault(file, set()).add((reference.line - 1, reference.column, reference.name))

	if path not in positions:
		raise ValueError("No project symbol at this location.")
	before: State = capture(list(positions))
	after: State = {}
	for file, locations in positions.items():
		data: bytes = before[file]
		if data is None or len(data) + len(locations) * len(new.encode()) > 2000000:
			raise ValueError("Edited files cannot exceed 2 MB.")
		encoding: str = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
		lines: list[str] = data.decode(encoding).splitlines(keepends=True)
		for index, column, old in sorted(locations, reverse=True):
			line: str = lines[index]
			if not line.startswith(old, column):
				raise ValueError("Source changed during analysis. Retry.")
			lines[index] = line[:column] + new + line[column + len(old):]
		updated: str = "".join(lines)
		compile(updated, str(file), "exec", dont_inherit=True)
		after[file] = updated.encode(encoding)
	return apply(NAME, args, stop, snapshots, before, after)
