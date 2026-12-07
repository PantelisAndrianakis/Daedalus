import threading
from pathlib import Path

NAME: str = "detect_stuck"
DESCRIPTION: str = "Check for possible stalls by measuring change from the first sampled frame."
PARAMETERS: dict = {
	"window": ("string?", "Approved window ID, required in Full control"),
	"count": ("integer?", "2 to 30 frames, default 5"),
	"interval_ms": ("integer?", "50 to 2000 ms between samples, default 250"),
	"threshold": ("integer?", "Mean RGB difference percent, 0 to 100, default 1"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from collections.abc import Iterator
	from PIL import Image
	from ._frames import bounded, difference, samples

	limit: int = bounded(args.get("threshold", 1), 0, 100)
	frames: Iterator[Image.Image] = samples(args, stop)
	first: Image.Image = next(frames)
	peak: float = 0
	for image in frames:
		peak = max(peak, difference(first, image))

	args["_desktop"].window(args, stop, True)
	status: str = "Possible stall" if peak <= limit else "Motion detected"
	return f"{status}. Peak mean RGB difference {peak:.4f}% against {limit}%."
