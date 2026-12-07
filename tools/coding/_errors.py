import re
import threading
from collections.abc import Iterable

from ..coding_tools import Cancelled

ERROR: re.Pattern = re.compile(r"\b(?:fatal|error(?:s|\d+)?|failure|failed|fail|exception|panic|traceback|[a-z_]\w*(?:error|exception))\b|^\s*File \"[^\"]+\", line \d+|:\d+:\d+:\s*\S", re.I)

def summarize(lines: Iterable[str], stop: threading.Event, warnings: bool = False) -> str:
	found: dict[str, int] = {}
	for index, raw in enumerate(lines, 1):
		if stop.is_set():
			raise Cancelled("Stopped.")
		line: str = re.sub(r"\x1b\[[0-9;]*m", "", raw[:4000]).strip()
		if not warnings and re.search(r"\bwarning\b", line, re.I):
			continue
		if re.search(r"\b0 (?:errors?|failed|failures?)\b", line, re.I) and not re.search(r"\b[1-9]\d* (?:errors?|failed|failures?)\b", line, re.I):
			continue
		if ERROR.search(line) or (warnings and "warning" in line.lower()):
			found.setdefault(line[:500], index)
			if len(found) == 100:
				break
	result: str = "\n".join(f"Log line {index}: {line}" for line, index in found.items())
	if len(result) > 18000 or len(found) == 100:
		return result[:18000] + "\n[diagnostics truncated]"
	return result or "No matching diagnostics."
