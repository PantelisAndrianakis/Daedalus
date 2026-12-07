import re
import threading
from io import StringIO
from pathlib import Path

from . import edit_file

NAME: str = "apply_diff"
DESCRIPTION: str = "Apply a single-file unified diff to a previously read UTF-8 file. Requires exact line positions and context. Use create_diff for a preview."
PARAMETERS: dict = {
	"path": ("string", "Absolute path of the existing target"),
	"patch": ("string", "Unified diff text with --- and +++ headers and @@ hunks"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	text: str = snapshots[path].decode("utf-8-sig")
	source: list[str] = StringIO(text).readlines()
	ending: str = "\r\n" if "\r\n" in text else "\n"
	lines: list[str] = args["patch"].replace("\r\n", "\n").split("\n")
	if lines[-1] == "":
		lines.pop()
	if lines and lines[0].startswith("diff --git "):
		lines.pop(0)
		if lines and lines[0].startswith("index "):
			lines.pop(0)
	for prefix, side in (("--- ", "a/"), ("+++ ", "b/")):
		if not lines or not lines[0].startswith(prefix):
			raise ValueError("Expected unified diff headers.")
		label: str = lines.pop(0)[4:].split("\t")[0]
		if ".." in label.split("/") or not (label == path.name or path.as_posix().endswith("/" + label.removeprefix(side))):
			raise ValueError("Patch header does not match the target.")

	output: list[str] = []
	cursor: int = 0
	index: int = 0
	while index < len(lines):
		header = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@.*", lines[index])
		if not header:
			raise ValueError("Expected a unified diff hunk.")
		index += 1
		oldCount: int = int(header[2] or 1)
		newCount: int = int(header[4] or 1)
		start: int = int(header[1]) - int(oldCount > 0)
		target: int = int(header[3]) - int(newCount > 0)
		if not cursor <= start <= len(source) or target != len(output) + start - cursor:
			raise ValueError("Invalid or overlapping hunk positions.")
		output.extend(source[cursor:start])
		cursor = start
		while index < len(lines) and not lines[index].startswith("@@ "):
			line: str = lines[index]
			if not line or line[0] not in " +-":
				raise ValueError("Invalid patch line.")
			index += 1
			value: str = line[1:]
			if index < len(lines) and lines[index] == "\\ No newline at end of file":
				index += 1
			else:
				value += ending
			if line[0] != "+":
				if cursor >= len(source) or source[cursor].replace("\r\n", "\n") != value.replace("\r\n", "\n"):
					raise ValueError(f"Patch mismatch at line {cursor + 1}.")
				value = source[cursor]
				cursor += 1
			if line[0] != "-":
				output.append(value)
		if cursor != start + oldCount or len(output) != target + newCount:
			raise ValueError("Patch line counts do not match the hunk header.")

	output.extend(source[cursor:])
	if any(not line.endswith("\n") for line in output[:-1]):
		raise ValueError("Missing newline before end of file.")
	updated: str = "".join(output)
	if updated == text:
		raise ValueError("Patch has no effect.")
	args["updated"] = updated
	return edit_file.run(path, args, stop, snapshots)
