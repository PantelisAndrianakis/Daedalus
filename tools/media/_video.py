import json
import math
import os
import subprocess
import time
from fractions import Fraction
from pathlib import Path

EXTENSIONS: tuple = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi")
SOUNDS: tuple = (".wav", ".mp3", ".flac", ".ogg", ".m4a")
FLAGS: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def command(path: Path, probe: bool = False) -> list[str]:
	if path.suffix.lower() not in EXTENSIONS + SOUNDS or not path.is_file():
		raise ValueError("Select a local MP4, MOV, MKV, WebM or AVI video, or a WAV, MP3, FLAC, OGG or M4A sound.")

	name: str = "ffprobe" if probe else "ffmpeg"
	for folder in os.get_exec_path():
		executable: Path = Path(folder) / (name + ".exe" if os.name == "nt" else name)
		if executable.is_absolute() and executable.is_file():
			return [str(executable), "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,avi,wav,mp3,flac,ogg"]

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

HERE: Path = Path(__file__).resolve().parents[2]

def length(path: Path) -> float:
	"""Seconds of a video or sound file."""
	seconds: float = float(read(path, ["-show_entries", "format=duration", "-of", "csv=p=0"], True) or 0)
	if not math.isfinite(seconds) or seconds <= 0:
		raise ValueError(f"{path} has no known length.")
	return seconds

def hasSound(path: Path) -> bool:
	return bool(read(path, ["-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0"], True).strip())

def cut(path: Path, start: float, seconds: float) -> Path:
	"""A clip of the video from start, seconds long, re-encoded in temp/clips to the MJPEG AVI that sd-cli reads."""
	folder: Path = HERE / "temp" / "clips"
	folder.mkdir(parents=True, exist_ok=True)
	clip: Path = folder / f"{path.stem}-{start:g}.avi"
	# A tenth of a second more than needed, so the part still holds the frame after its last whole second.
	if subprocess.run(command(path) + ["-y", "-ss", str(start), "-t", str(seconds + 0.1), "-i", str(path), "-c:v", "mjpeg", "-q:v", "2", "-c:a", "pcm_f32le", str(clip)], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FLAGS).returncode or not clip.is_file():
		raise ValueError(f"Cannot cut {path} at {start:g} seconds.")
	return clip

def parseRegion(text: str) -> tuple[int, int, int, int]:
	"""x,y,width,height in pixels, as the region argument of generate_image and generate_video gives it."""
	try:
		numbers: list[int] = [int(part) for part in text.replace(" ", "").split(",")]
	except ValueError:
		numbers = []
	if len(numbers) != 4 or min(numbers) < 0 or not numbers[2] or not numbers[3]:
		raise ValueError("Give region as x,y,width,height in pixels, such as 120,80,300,200.")
	return (numbers[0], numbers[1], numbers[2], numbers[3])

def keepOutside(source: Path, made: Path, region: tuple[int, int, int, int]) -> None:
	"""Put source back over made everywhere but region (x, y, width, height in source pixels) with a soft edge, so a correction changes only that box. Both are images or both videos; a video keeps the source's sound."""
	from PIL import Image, ImageDraw, ImageFilter, ImageOps

	video: bool = made.suffix.lower() in EXTENSIONS
	sizes: list[tuple[int, int]] = []
	for path in (source, made):
		if video:
			pair: list[str] = read(path, ["-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0"], True).decode().strip().split(",")
			sizes.append((int(pair[0]), int(pair[1])))
		else:
			with Image.open(path) as picture:
				sizes.append(picture.size)
	# The workflows crop the source to made's shape around its centre, then scale it; the region follows the same mapping.
	scale: float = max(sizes[1][0] / sizes[0][0], sizes[1][1] / sizes[0][1])
	left: float = (sizes[0][0] * scale - sizes[1][0]) / 2
	top: float = (sizes[0][1] * scale - sizes[1][1]) / 2
	mask: Image.Image = Image.new("L", sizes[1], 0)
	ImageDraw.Draw(mask).rectangle((region[0] * scale - left, region[1] * scale - top, (region[0] + region[2]) * scale - left, (region[1] + region[3]) * scale - top), fill=255)
	mask = mask.filter(ImageFilter.GaussianBlur(max(2, min(sizes[1]) // 40)))
	if not video:
		with Image.open(source) as original, Image.open(made) as redrawn:
			Image.composite(redrawn.convert("RGB"), ImageOps.fit(original.convert("RGB"), sizes[1], Image.Resampling.LANCZOS), mask).save(made)
		return
	shape: str = f"{sizes[1][0]}:{sizes[1][1]}"
	maskFile: Path = made.with_name(made.stem + "-mask.png")
	corrected: Path = made.with_name(made.stem + "-corrected.avi")
	mask.save(maskFile)
	graph: str = f"[0:v]scale={shape}:force_original_aspect_ratio=increase,crop={shape},setsar=1[bg];[2:v]format=gray[m];[1:v][m]alphamerge[fg];[bg][fg]overlay=shortest=1[out]"
	try:
		failed: int = subprocess.run([command(made)[0], "-v", "error", "-y", "-i", str(source), "-i", str(made), "-loop", "1", "-i", str(maskFile), "-filter_complex", graph, "-map", "[out]", "-map", "0:a?", "-c:v", "mjpeg", "-q:v", "2", "-c:a", "pcm_f32le", "-shortest", str(corrected)], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FLAGS).returncode
	finally:
		maskFile.unlink()
	if failed or not corrected.is_file():
		raise ValueError(f"Cannot put {source} back around the corrected region of {made}.")
	corrected.replace(made)

def lastFrame(path: Path) -> Path:
	"""The video's last frame as a PNG in temp/frames, to start the next video where this one ends."""
	folder: Path = HERE / "temp" / "frames"
	folder.mkdir(parents=True, exist_ok=True)
	frame: Path = folder / (path.stem + "-last.png")
	# Starting one second before the end with -sseof and rewriting one file per frame with -update leaves the last frame.
	if subprocess.run(command(path) + ["-y", "-sseof", "-1", "-i", str(path), "-update", "1", str(frame)], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FLAGS).returncode or not frame.is_file():
		raise ValueError(f"Cannot read the last frame of {path}.")
	return frame

def join(paths: list[Path], overlap: bool = False) -> Path:
	"""Join videos end to end into generated/ without re-encoding. With overlap, each part after the first drops its first frame, which repeats the previous part's last one."""
	output: Path = HERE / "generated" / (time.strftime("%Y%m%d-%H%M%S") + "-joined" + paths[0].suffix.lower())
	output.parent.mkdir(exist_ok=True)
	lines: list[str] = []
	for index, path in enumerate(paths):
		command(path)
		lines.append("file '" + str(path.resolve()).replace("'", "'\\''") + "'")
		if overlap and index:
			rate: Fraction = Fraction(read(path, ["-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0"], True).decode().strip())
			# The MJPEG that sd-cli writes has only keyframes, and ffmpeg drops packets before the in point, so half a frame in drops only the first frame.
			lines.append(f"inpoint {float(Fraction(1, 2) / rate):.6f}")
	listing: Path = output.with_suffix(".txt")
	listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
	try:
		# ponytail: stream copy needs matching size, codec and audio in every part; re-encode if mixed models ever get joined.
		failed: subprocess.CompletedProcess = subprocess.run(command(paths[0])[:3] + ["-y", "-protocol_whitelist", "file", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(output)], stdin=subprocess.DEVNULL, capture_output=True, creationflags=FLAGS)
	finally:
		listing.unlink()
	if failed.returncode or not output.is_file():
		raise ValueError("Cannot join these videos; they need the same size, codec and sound. " + failed.stderr.decode("utf-8", "replace").strip())
	return output
