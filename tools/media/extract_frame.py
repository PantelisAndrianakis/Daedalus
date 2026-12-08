import threading
from pathlib import Path

from . import _video

NAME: str = "extract_frame"
DESCRIPTION: str = "Save one frame of a video as a PNG in the generated folder and show it in the chat, for example to edit it with generate_image or to start a new video from it."
PARAMETERS: dict = {
	"video": ("string", "Video file"),
	"at": ("string?", "Seconds into the video, such as 2.5, or last for the final frame; the first frame when omitted"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	# A relative path is read from the chat's project folder.
	source: Path = Path(args["video"]) if Path(args["video"]).is_absolute() or path is None else path / args["video"]
	at: str = args.get("at", "0").strip().lower()
	if at == "last":
		frame: bytes = _video.lastFrame(source).read_bytes()
	else:
		try:
			seconds: float = float(at)
		except ValueError:
			raise ValueError("Give at as seconds, such as 2.5, or last.") from None
		if seconds < 0:
			raise ValueError("Give at as seconds from 0, or last.")
		frame = _video.read(source, ["-ss", str(seconds), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"])
		if not frame:
			raise ValueError(f"{source} has no frame at {seconds} seconds.")
	output: Path = _video.HERE / "generated" / (f"{source.stem}-last.png" if at == "last" else f"{source.stem}-{at}s.png")
	output.parent.mkdir(exist_ok=True)
	output.write_bytes(frame)
	args["_service"](output)
	return f"Saved {output}. It is shown in the chat."
