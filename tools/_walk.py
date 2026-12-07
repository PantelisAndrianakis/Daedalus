import fnmatch
import os
import threading
import time
from pathlib import Path
from typing import Any

from .coding_tools import Cancelled

def matches(root: Path, pattern: str, stop: threading.Event, expression: Any = None, context: int = 0) -> str:
	if not root.is_dir() or not pattern or not 0 <= context <= 5:
		raise ValueError("Expected a directory, nonempty pattern and 0 to 5 context lines.")

	parts: list[str] = pattern.replace("\\", "/").split("/")
	if "" in parts or ".." in parts:
		raise ValueError("Use a relative pattern.")
	if len(parts) == 1:
		parts.insert(0, "**")

	deadline: float = time.monotonic() + 10
	output: list[str] = []
	skipped: int = 0
	def reportError(error: OSError) -> None:
		nonlocal skipped
		skipped += 1

	for folder, dirs, files in os.walk(root, onerror=reportError):
		if stop.is_set():
			raise Cancelled("Stopped.")
		if time.monotonic() > deadline:
			return "\n".join(output) + "\n[search limit reached]"

		base: Path = Path(folder)
		dirs[:] = [d for d in dirs if d not in (".git", ".svn", "node_modules", ".venv", "__pycache__") and (base / d).resolve() == base / d]
		for name in files:
			if stop.is_set():
				raise Cancelled("Stopped.")
			if time.monotonic() > deadline or len(output) >= 100:
				return "\n".join(output) + "\n[search limit reached]"

			file: Path = base / name
			relative: str = file.relative_to(root).as_posix()
			positions: set[int] = {0}
			segments: list[str] = relative.split("/")
			for part in parts:
				if not positions:
					break
				if part == "**":
					positions = set(range(min(positions), len(segments) + 1))
				else:
					positions = {i + 1 for i in positions if i < len(segments) and fnmatch.fnmatch(segments[i], part)}

			if len(segments) not in positions:
				continue

			try:
				if file.is_symlink() or file.resolve() != file or not file.is_file():
					continue
				if expression is None:
					output.append(str(file))
					continue
				if file.stat().st_size > 2000000:
					skipped += 1
					continue

				lines: list[str] = file.read_text(encoding="utf-8-sig").splitlines()
				last: int = -1
				for i, line in enumerate(lines):
					if i % 128 == 0:
						if stop.is_set():
							raise Cancelled("Stopped.")
						if time.monotonic() > deadline:
							return "\n".join(output) + "\n[search limit reached]"

					if expression.search(line, timeout=0.1):
						for j in range(max(last + 1, i - context), min(len(lines), i + context + 1)):
							output.append(f"{relative}:{j + 1}: {lines[j][:400]}")
							last = j
						if len(output) >= 100:
							break
			except TimeoutError:
				raise ValueError("Regular expression timed out.")
			except (UnicodeError, OSError):
				skipped += 1

	return ("\n".join(output) or "No matches.") + (f"\nSkipped {skipped} inaccessible, large or non-text files." if skipped else "")
