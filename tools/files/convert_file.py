import os
import shutil
import subprocess
import threading
from pathlib import Path

NAME: str = "convert_file"
DESCRIPTION: str = "Convert an image, video or audio file to another format, written next to the source with the new extension. Images: png, jpg, webp, bmp, gif, tiff, ico or pdf. Video and audio (needs ffmpeg): mp4, webm, mkv, mov, avi, gif, mp3, wav, ogg, flac or m4a; video to an audio format keeps only the sound. Never overwrites."
PARAMETERS: dict = {
	"path": ("string", "Absolute source file"),
	"format": ("string", "Target extension without the dot, for example mp4, png or mp3"),
}
IMAGES: dict[str, str] = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "webp": "WEBP", "bmp": "BMP", "gif": "GIF", "tif": "TIFF", "tiff": "TIFF", "ico": "ICO", "pdf": "PDF"}
# Encoders for players and browsers; other targets use ffmpeg's defaults for the container.
MEDIA: dict[str, list[str]] = {
	"mp4": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart"],
	"m4v": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"],
	"mov": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"],
	"webm": ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "32", "-c:a", "libopus"],
	"mkv": [],
	"avi": [],
	"gif": ["-vf", "fps=12,scale='min(640,iw)':-2:flags=lanczos", "-an"],
	"mp3": ["-vn", "-c:a", "libmp3lame", "-q:a", "2"],
	"wav": ["-vn"],
	"ogg": ["-vn", "-c:a", "libvorbis"],
	"flac": ["-vn"],
	"m4a": ["-vn", "-c:a", "aac"],
}
MEDIA_SOURCES: tuple[str, ...] = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".gif", ".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus", ".wma", ".wmv", ".flv", ".mpg", ".mpeg", ".ts")

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	target: str = args["format"].strip().lower().removeprefix(".")
	if not path.is_file():
		raise ValueError(f"Expected a regular file: {path}")
	output: Path = path.with_suffix("." + target)
	if output.exists():
		raise ValueError(f"{output} already exists. Move or delete it first.")
	source: str = path.suffix.lower()
	# A GIF source or target is animation for ffmpeg unless both ends are images.
	if target in IMAGES and (source not in MEDIA_SOURCES or source == ".gif"):
		return image(path, output, IMAGES[target])
	if target in MEDIA and source in MEDIA_SOURCES:
		return media(path, output, MEDIA[target], stop)
	raise ValueError(f"Cannot convert {source or 'this file'} to {target}. Images: {', '.join(sorted(IMAGES))}. Video and audio: {', '.join(sorted(MEDIA))}.")

def image(path: Path, output: Path, kind: str) -> str:
	from PIL import Image, ImageOps

	with Image.open(path) as source:
		picture: Image.Image = ImageOps.exif_transpose(source)
		picture.load()
	if kind in ("JPEG", "BMP", "PDF") and picture.mode not in ("RGB", "L"):
		# Formats without alpha get transparent areas flattened onto white.
		flat: Image.Image = Image.new("RGB", picture.size, "white")
		rgba: Image.Image = picture.convert("RGBA")
		flat.paste(rgba, mask=rgba.getchannel("A"))
		picture = flat
	with output.open("xb") as stream:
		picture.save(stream, format=kind, **({"quality": 92} if kind in ("JPEG", "WEBP") else {}))
	return f"Saved {output}"

def media(path: Path, output: Path, options: list[str], stop: threading.Event) -> str:
	ffmpeg: str | None = shutil.which("ffmpeg")
	if not ffmpeg:
		raise ValueError("Install ffmpeg on PATH to convert video and audio.")
	command: list[str] = [ffmpeg, "-v", "error", "-n", "-i", str(path), *options, str(output)]
	process: subprocess.Popen = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
	# ponytail: stderr is read after exit; ffmpeg at -v error writes little, so the pipe never fills.
	while process.poll() is None:
		if stop.wait(0.2):
			process.kill()
			process.wait()
			output.unlink(missing_ok=True)
			raise ValueError("Stopped. The partial file was removed.")
	error: str = process.stderr.read().decode("utf-8", "replace").strip()
	if process.returncode:
		output.unlink(missing_ok=True)
		raise ValueError(f"ffmpeg failed: {error[-600:] or f'exit {process.returncode}'}")
	return f"Saved {output} ({os.path.getsize(output)} bytes)"
