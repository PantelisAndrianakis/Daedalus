import threading
from pathlib import Path
import psutil
import json

from ..coding_tools import Cancelled

NAME: str = "memory_monitor"
DESCRIPTION: str = "Sample resident process memory and report peak and change in bytes."
PARAMETERS: dict = {
	"pid": ("integer", "Running game process ID"),
	"samples": ("integer?", "1 to 30 readings one second apart, default 1"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	process: psutil.Process = psutil.Process(args["pid"])
	readings: list[int] = []
	samples: int = args.get("samples", 1)
	if not 1 <= samples <= 30:
		raise ValueError("Choose 1 to 30 samples.")

	for index in range(samples):
		if stop.wait(1 if index else 0):
			raise Cancelled("Stopped.")

		rss: int = process.memory_info().rss
		if not process.is_running():
			raise ValueError("Process exited or its ID changed.")
		readings.append(rss)
	return json.dumps({"pid": process.pid, "samples": samples, "rssBytes": readings[-1], "peakRssBytes": max(readings), "changeBytes": readings[-1] - readings[0]})
