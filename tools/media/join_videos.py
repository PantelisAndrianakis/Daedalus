import threading
from pathlib import Path

from . import _video

NAME: str = "join_videos"
DESCRIPTION: str = "Join videos end to end into one new video file in the generated folder, without re-encoding, and show it in the chat. Give the files, or latest to take the newest videos made by generate_video, oldest first."
PARAMETERS: dict = {
	"videos": ("string?", "Video files to join in order, one path per line"),
	"latest": ("integer?", "Join the newest this many videos in the generated folder instead, oldest first"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	paths: list[Path] = []
	if args.get("latest"):
		# Generated names start with the time they were made, so name order is age order.
		paths = sorted(file for file in (_video.HERE / "generated").iterdir() if file.suffix.lower() in _video.EXTENSIONS)[-args["latest"]:]
	else:
		for line in args.get("videos", "").splitlines():
			text: str = line.strip()
			if not text:
				continue
			name: Path = Path(text)
			# A relative path is read from the chat's project folder.
			paths.append(name if name.is_absolute() or path is None else path / name)
	if len(paths) < 2:
		raise ValueError("Give two or more videos in videos, or latest of 2 or more.")
	output: Path = args["_service"](_video.join(paths))
	return f"Joined {len(paths)} videos into {output}:\n" + "\n".join(str(file) for file in paths)
