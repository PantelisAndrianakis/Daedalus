import threading
from pathlib import Path
import json
from math import ceil, fsum

from ._trace import number, rows

NAME: str = "fps_monitor"
DESCRIPTION: str = "Measure average frames per second and frame time percentiles from a single game stream."
PARAMETERS: dict = {
	"path": ("string", "Absolute CSV path with frameMs, FrameTime or MsBetweenPresents in milliseconds"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	frames: list[float] = []
	for row in rows(path, stop):
		stream: tuple = (row.get("Application"), row.get("ProcessID"), row.get("SwapChainAddress"))
		if not frames:
			first: tuple = stream
		elif first != stream:
			raise ValueError("Export one application, process and swap chain.")

		duration: float = float(number(row.get("frameMs", row.get("MsBetweenPresents", row.get("FrameTime", "")))))
		if duration <= 0:
			raise ValueError("Frame times must be positive.")
		frames.append(duration)

	frames.sort()
	count: int = len(frames)
	mean: float = fsum(frames) / count
	return json.dumps({"frames": count, "fps": 1000 / mean, "meanMs": mean, "p95Ms": frames[ceil(count * 0.95) - 1], "p99Ms": frames[ceil(count * 0.99) - 1], "maxMs": frames[-1]}, allow_nan=False)
