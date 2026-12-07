import re

_SENSITIVE: re.Pattern = re.compile(r"(?i)password|passwd|authorization|cookie|bearer\s|secret|token|api[_-]?key|private[_-]?key|credential|://[^/\s]+@|https?://\S+\?|[A-Za-z0-9_-]{32,}")

def redact(text: str) -> str:
	lines: list[str] = []
	for line in text.splitlines():
		lines.append("[redacted]" if _SENSITIVE.search(line) else line)
	return "\n".join(lines)
