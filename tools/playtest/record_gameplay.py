import threading
from pathlib import Path

NAME: str = "record_gameplay"
DESCRIPTION: str = "Record a silent MP4 of the approved window in Daedalus/recordings using FFmpeg."
PARAMETERS: dict = {
	"window": ("string?", "Approved window ID, required in Full control"),
	"seconds": ("integer?", "Positive duration in seconds, default 5"),
	"fps": ("integer?", "Frames per second, default 10"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import os
	import shutil
	import uuid
	import subprocess
	import time
	from PIL import Image
	from ._frames import frame, wait

	seconds: int = args.get("seconds", 5)
	if seconds < 1:
		raise ValueError("Choose a positive duration in seconds.")

	fps: int = args.get("fps", 10)
	if fps < 1:
		raise ValueError("Choose a positive fps.")
	encoder: Path | None = None
	for directory in os.get_exec_path():
		candidate: Path = Path(directory) / "ffmpeg.exe"
		if candidate.is_absolute() and candidate.is_file():
			encoder = candidate
			break

	if not encoder:
		raise ValueError("Install FFmpeg with libx264 and add it to PATH.")

	args["_desktop"].activate(args, stop)
	directory: Path = Path(__file__).resolve().parents[2] / "recordings"
	directory.mkdir(exist_ok=True)
	if directory.is_symlink() or directory.resolve() != directory:
		raise ValueError("Recordings folder must be a local directory without links.")

	output: Path = directory / f"gameplay-{uuid.uuid4().hex}.mp4"
	reserve: int = 256 * 1024 * 1024
	image: Image.Image = frame(args, stop)
	size: tuple[int, int] = image.size
	command: list[str] = [str(encoder), "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{image.width}x{image.height}", "-framerate", str(fps), "-i", "pipe:0", "-an", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-movflags", "frag_keyframe+empty_moov", "-g", str(fps), "-f", "mp4", "pipe:1"]
	with output.open("xb") as video, subprocess.Popen(command, stdin=subprocess.PIPE, stdout=video, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as process:
		try:
			start: float = time.monotonic()
			for index in range(seconds * fps):
				if index:
					wait(args, stop, start + index / fps)
					image = frame(args, stop)
					if image.size != size:
						raise ValueError("Window resized during recording.")

				if index % fps == 0 and shutil.disk_usage(directory).free < reserve:
					raise ValueError("Recording stopped to preserve 256 MiB of free space.")

				args["_desktop"].window(args, stop, True)
				process.stdin.write(image.tobytes())

			process.stdin.close()
			deadline: float = time.monotonic() + 15
			while process.poll() is None:
				args["_desktop"].window(args, stop, True)
				if time.monotonic() > deadline:
					raise ValueError("FFmpeg timed out.")

				stop.wait(0.025)

			if process.returncode:
				raise ValueError(f"FFmpeg failed with exit code {process.returncode}.")
		finally:
			if process.poll() is None:
				process.kill()

	args["_desktop"].window(args, stop, True)
	return f"Saved {seconds * fps} silent frames at {fps} fps to {output}"
