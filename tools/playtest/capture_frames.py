import threading
from pathlib import Path

NAME: str = "capture_frames"
DESCRIPTION: str = "Save a series of approved game window PNGs in a fresh chat folder."
PARAMETERS: dict = {
	"window": ("string?", "Approved window ID, required in Full control"),
	"count": ("integer?", "2 to 30 frames, default 5"),
	"interval_ms": ("integer?", "50 to 2000 ms between samples, default 250"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ._frames import folder, samples

	output: Path = folder(args)
	paths: list[str] = []
	for index, image in enumerate(samples(args, stop)):
		target: Path = output / f"{index:03}.png"
		with target.open("xb") as stream:
			image.save(stream, "PNG")

		paths.append(str(target))

	args["_desktop"].window(args, stop, True)
	return "\n".join(paths)
