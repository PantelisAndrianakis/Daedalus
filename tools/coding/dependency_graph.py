import threading
from pathlib import Path
import ast
import re

from ._history import files

NAME: str = "dependency_graph"
DESCRIPTION: str = "List module imports and class inheritance in Python and Java source. Java matching is approximate."
PARAMETERS: dict = {
	"path": ("string", "Absolute file or project directory"),
	"pattern": ("string?", "Optional file glob, default *"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	output: list[str] = []
	for file in files(path, stop, args.get("pattern", "*")):
		if file.suffix not in (".py", ".java"):
			continue
		label: str = str(file.relative_to(path)) if file != path else file.name
		if file.stat().st_size > 2000000:
			output.append(f"{label}: skipped file over 2 MB")
			continue
		try:
			text: str = file.read_text(encoding="utf-8-sig")
			if file.suffix == ".py":
				for node in ast.walk(ast.parse(text, str(file))):
					if isinstance(node, ast.Import):
						for alias in node.names:
							output.append(f"{label}:{node.lineno} imports {alias.name}")
					elif isinstance(node, ast.ImportFrom):
						names: str = ", ".join(alias.name for alias in node.names)
						output.append(f"{label}:{node.lineno} imports {names} from {'.' * node.level}{node.module or ''}")
					elif isinstance(node, ast.ClassDef):
						for base in node.bases:
							output.append(f"{label}:{node.lineno} {node.name} inherits {ast.unparse(base)}")
			else:
				for match in re.finditer(r"(?m)^\s*import\s+(?:static\s+)?([\w.*]+)\s*;|\b(?:class|interface|enum|record)\s+(\w+)[^{;]*?\b(extends|implements)\s+([^{;]+)", text):
					if match[1]:
						output.append(f"{label} imports {match[1]}")
					else:
						output.append(f"{label} {match[2]} {match[3]} {match[4].strip()}")
		except (SyntaxError, UnicodeError) as error:
			output.append(f"{label}: {error}")
		if len(output) >= 500:
			break
	result: str = "\n".join(output)
	if len(result) > 24000 or len(output) >= 500:
		return result[:24000] + "\n[graph truncated]"
	return result or "No dependencies found."
