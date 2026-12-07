import json
import math
import os
import subprocess
from pathlib import Path

EXTENSIONS: tuple = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi")
FLAGS: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def command(path: Path, probe: bool = False) -> list[str]:
	if path.suffix.lower() not in EXTENSIONS or not path.is_file():
		raise ValueError("Select a local MP4, MOV, MKV, WebM or AVI video.")

	name: str = "ffprobe" if probe else "ffmpeg"
	for folder in os.get_exec_path():
		executable: Path = Path(folder) / (name + ".exe" if os.name == "nt" else name)
		if executable.is_absolute() and executable.is_file():
			return [str(executable), "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,avi"]

	raise ValueError(f"Install {name} on PATH.")

def read(path: Path, options: list[str], probe: bool = False) -> bytes:
	try:
		return subprocess.check_output(command(path, probe) + ["-i", str(path)] + options, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FLAGS, timeout=30)
	except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
		raise ValueError("Cannot decode the requested video or track.") from error

def duration(path: Path) -> float:
	info: dict = json.loads(read(path, ["-select_streams", "V:0", "-show_entries", "stream=width,height:format=duration", "-of", "json"], True))
	seconds: float = float(info.get("format", {}).get("duration", 0))
	if not info.get("streams") or not math.isfinite(seconds) or seconds <= 0:
		raise ValueError("No playable video with a known duration.")
	return seconds

def poster(frame: bytes) -> bytes:
	"""A PNG frame with a play badge drawn in its centre, so the chat shows the image as a playable video."""
	import io

	from PIL import Image, ImageDraw

	with Image.open(io.BytesIO(frame)) as source:
		image: Image.Image = source.convert("RGB")
	draw: ImageDraw.ImageDraw = ImageDraw.Draw(image, "RGBA")
	radius: int = min(image.size) // 8
	x: int = image.width // 2
	y: int = image.height // 2
	draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(0, 0, 0, 150))
	draw.polygon([(x - radius // 3, y - radius // 2), (x - radius // 3, y + radius // 2), (x + radius // 2, y)], fill=(255, 255, 255, 230))
	output: io.BytesIO = io.BytesIO()
	image.save(output, "PNG")
	return output.getvalue()
