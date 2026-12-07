import threading
from pathlib import Path

NAME: str = "compare_screenshots"
DESCRIPTION: str = "Compare two local PNG screenshots of equal dimensions offline."
PARAMETERS: dict = {
	"path": ("string", "Absolute first PNG path"),
	"other": ("string", "Absolute second PNG path"),
	"threshold": ("integer?", "Mean RGB difference percent, 0 to 100, default 1"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from PIL import Image
	from ..coding_tools import Cancelled
	from ._frames import bounded, difference

	limit: int = bounded(args.get("threshold", 1), 0, 100)
	images: list[Image.Image] = []
	for file in (path, Path(args["other"])):
		if stop.is_set():
			raise Cancelled("Stopped.")

		if not file.is_absolute() or ".." in file.parts or file.drive.startswith("\\\\") or file.is_reserved() or ":" in str(file)[2:] or not file.is_file():
			raise ValueError("Use absolute local PNG paths.")

		with Image.open(file, formats=["PNG"]) as image:
			bounded(image.width * image.height, 1, 24000000)
			images.append(image.convert("RGB"))

	change: float = difference(*images)
	status: str = "Stable" if change <= limit else "Changed"
	return f"{status}. Mean RGB difference {change:.4f}% against {limit}%."
