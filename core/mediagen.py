"""Local image and video generation with stable-diffusion.cpp. Each model in models/models.json is a folder whose workflow.dgl sd-cli runs."""
import collections
import os
import re
import subprocess
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

from core import downloads
from core.config import DEFAULTS, HERE, IS_WINDOWS, NO_WINDOW, mediaModels
from core.server import releaseAssets, sha256File
from ui import lang

# A pinned release: every archive is checked against the SHA-256 GitHub publishes before it is unpacked.
SD_TAG: str = "master-1203-da1c031"
SD_DIR: Path = Path(HERE, "sd.cpp", SD_TAG)
SD_NAME: str = "sd-cli.exe" if IS_WINDOWS else "sd-cli"
OFF: str = "Off"
AUTO: dict[str, str] = {"image": DEFAULTS["image_model"], "video": DEFAULTS["video_model"]}
# ponytail: read once at import, so edits to models.json take effect on restart.
MODELS: dict[str, dict[str, dict]] = {kind: mediaModels(kind) for kind in AUTO}
EXTENSION: dict[str, str] = {"image": ".png", "video": ".avi"}
OUTPUT_DIR: Path = Path(HERE, "generated")
WORKFLOW: str = "workflow.dgl"
# Starts from the image in first_frame_path; image models also read strength, the share of it redrawn.
WORKFLOW_IMAGE: str = "workflow-image.dgl"
# Video forks that have them: makes the picture for the sound in sound_path (optionally from first_frame_path), and redraws the video in video_path to strength.
WORKFLOW_SOUND: str = "workflow-sound.dgl"
WORKFLOW_VIDEO: str = "workflow-video.dgl"
# Tool inputs and the workflow variables that receive them.
_INPUTS: dict[str, str] = {"image": "first_frame_path", "sound": "sound_path", "video": "video_path"}
# ponytail: 5 s parts fit 24 GB at MiniMax H3's sizes; make it a models.json field if a model needs another length.
SEGMENT_SECONDS: int = 5
# Pixels times frames of the largest part proven on 24 GB with MiniMax H3 (1024x576, 5 s). Far above it sd-cli dies when sampling starts
# (1920x1088 for 5 s: CUDA illegal memory access), so larger pictures are made in shorter parts.
# ponytail: one budget for every model and card; make it a models.json field if another model proves a different limit.
PART_VOLUME: int = 1024 * 576 * 121
_COMPLETE: str = ".daedalus-complete"
# A sampling bar reads "|=====>   | 3/30 - 1.23s/it"; loading bars count tensors in GB/s instead.
_STEP: re.Pattern = re.compile(r"\|\s*(\d+)/(\d+)\s+-\s+[\d.]+(?:s/it|it/s)")
_BAR: re.Pattern = re.compile(r"\d+/\d+\s+-\s+[\d.]+\s*(?:s/it|it/s|[KMG]?B/s)")
_lock: threading.Lock = threading.Lock()

class _Progress:
	"""Turns the progress events of core.downloads.download into report(done, total) calls."""
	def __init__(self, report: Callable[[int, int], None]):
		self.report: Callable[[int, int], None] = report

	def put(self, event: tuple) -> None:
		if event[0] == "progress":
			self.report(event[1][0], event[1][1])

def sdAssets() -> list[str]:
	"""The CUDA build and its runtime on Windows; Linux has no CUDA build, so the Vulkan one."""
	commit: str = SD_TAG.rsplit("-", 1)[1]
	if IS_WINDOWS:
		return [f"sd-master-{commit}-bin-win-cuda12-x64.zip", "cudart-sd-bin-win-cu12-x64.zip"]
	return [f"sd-master-{commit}-bin-Linux-Ubuntu-26.04-x86_64-vulkan.zip"]

def findCli() -> str:
	for folder, _dirs, files in os.walk(SD_DIR):
		if SD_NAME in files:
			return os.path.join(folder, SD_NAME)
	return ""

def choices(kind: str) -> list[str]:
	return [AUTO[kind], *MODELS[kind], OFF]

def choose(kind: str, setting: str, system: dict) -> str | None:
	"""The model label to run: the setting itself, or for Auto the first listed model this PC meets, else the last. None when off, without models or without an NVIDIA GPU."""
	if setting == OFF or not system.get("gpu") or not MODELS[kind]:
		return None
	if setting in MODELS[kind]:
		return setting
	for label, model in MODELS[kind].items():
		if system["vram_total_gb"] >= model["min_vram_gb"] and system["ram_total_gb"] >= model["min_ram_gb"]:
			return label
	return label

def folder(kind: str, label: str) -> Path:
	return Path(HERE, "models", MODELS[kind][label]["repo"].replace("/", "__"))

def ready(kind: str, label: str, image: bool = False) -> bool:
	"""Downloaded, with sd-cli; with image, also holding the image workflow, which folders downloaded before it existed lack until download() fetches the pinned revision again."""
	place: Path = folder(kind, label)
	return (place / _COMPLETE).is_file() and bool(findCli()) and (not image or (place / WORKFLOW_IMAGE).is_file())

def describe(kind: str, label: str) -> str:
	"""What the one-time download contains, for the download window."""
	model: dict = MODELS[kind][label]
	parts: list[str] = [lang.tr("{0} (about {1} GB, {2})").format(label, f"{model['download_gb']:.0f}", model['license'])]
	if not findCli():
		parts.append(lang.tr("stable-diffusion.cpp (about 1 GB)" if IS_WINDOWS else "stable-diffusion.cpp (about 50 MB)"))
	return lang.tr({"image": "Images are generated on this computer. This needs a one-time download of {0}.", "video": "Videos are generated on this computer. This needs a one-time download of {0}."}[kind]).format(lang.tr(" and ").join(parts))

def install(status: Callable[[str], None], report: Callable[[int, int], None]) -> None:
	"""Download, verify, then unpack sd-cli into sd.cpp/<tag>."""
	if findCli():
		return
	assets: dict[str, tuple[int, str]] = releaseAssets(SD_TAG, "leejet/stable-diffusion.cpp")
	SD_DIR.mkdir(parents=True, exist_ok=True)
	for name in sdAssets():
		if name not in assets or not assets[name][1]:
			raise RuntimeError(f"{name} with a SHA-256 is not in stable-diffusion.cpp release {SD_TAG}.")
		status(f"Downloading {name}...")
		archive: str = str(SD_DIR / name)
		downloads.download(f"https://github.com/leejet/stable-diffusion.cpp/releases/download/{SD_TAG}/{name}", archive, assets[name][0], {}, _Progress(report))
		if sha256File(archive) != assets[name][1]:
			os.remove(archive)
			raise RuntimeError(f"{name} failed its SHA-256 check and was deleted. Try the download again.")
	for name in sdAssets():
		with zipfile.ZipFile(SD_DIR / name) as archive:
			archive.extractall(SD_DIR)
		os.remove(SD_DIR / name)
	if not IS_WINDOWS:
		os.chmod(findCli(), 0o755)

def download(kind: str, label: str, report: Callable[[int, int], None]) -> None:
	"""Fetch the model folder of label into models/."""
	model: dict = MODELS[kind][label]
	target: Path = folder(kind, label)
	target.parent.mkdir(parents=True, exist_ok=True)
	# The disk check lives in hubDownload, which refuses up front when the missing files do not fit.
	downloads.hubDownload(model["repo"], report, revision=model["revision"], local_dir=str(target))
	(target / _COMPLETE).touch()

def partSeconds(label: str, values: dict) -> int:
	"""Seconds one part may hold at this size: 5, fewer for a large picture, never under 1. Sizes left to the workflow are small enough for 5."""
	if "width" not in values or "height" not in values:
		return SEGMENT_SECONDS
	fps: int = MODELS["video"][label].get("fps", 16)
	return max(1, min(SEGMENT_SECONDS, (PART_VOLUME // (values["width"] * values["height"]) - 1) // fps))

def longVideo(label: str, values: dict, stop: threading.Event, report: Callable[[str], None]) -> Path | None:
	"""A video longer than one part, joined into one file. Each part starts from the last frame of the part before; with sound it takes its own stretch of the sound, and a redrawn video is cut into matching parts."""
	from tools.media import _video

	parts: list[Path] = []
	left: int = values["seconds"]
	size: int = partSeconds(label, values)
	count: int = -(-left // size)
	while left > 0:
		report(lang.tr("{0}: part {1} of {2}").format(label, len(parts) + 1, count))
		start: int = len(parts) * size
		part: dict = values | {"seconds": min(left, size)}
		if "video" in values:
			part["video"] = str(_video.cut(Path(values["video"]), start, part["seconds"]))
		elif parts:
			part["image"] = str(_video.lastFrame(parts[-1]))
		if "sound" in values:
			part["sound_offset"] = start
		made: Path | None = generate("video", label, part, stop, report)
		if made is None:
			return None
		parts.append(made)
		left -= size
	# Text parts repeat the last frame of the part before, so the join drops it; with sound or a redrawn video, dropping it would skip a frame's sound.
	return _video.join(parts, "sound" not in values and "video" not in values)

def generate(kind: str, label: str, values: dict, stop: threading.Event, report: Callable[[str], None]) -> Path | None:
	"""Run the workflow of label with values as its DGL variables (prompt, seed, width, height; seconds becomes frames at the model's fps; image runs the image workflow from that first frame). The output file, or None when stopped."""
	if kind == "video" and values.get("seconds", 0) > partSeconds(label, values):
		return longVideo(label, values, stop, report)
	if "seconds" in values:
		fps: int = MODELS[kind][label].get("fps", 16)
		values = {key: value for key, value in values.items() if key != "seconds"} | {"frames": values["seconds"] * fps + 1, "fps": fps}
	script: str = WORKFLOW
	if "sound" in values:
		script = WORKFLOW_SOUND
		values = values | {"use_first_frame": "image" in values}
	elif "video" in values:
		from tools.media import _video

		script = WORKFLOW_VIDEO
		values = values | {"has_sound": _video.hasSound(Path(values["video"]))}
	elif "image" in values:
		script = WORKFLOW_IMAGE
	if not (folder(kind, label) / script).is_file():
		raise ValueError(f"{label} has no {script}, so it cannot make this. Choose another model in Settings.")
	# A correction redraws everything, then only region is kept from the result; the workflow never sees it.
	region: tuple[int, int, int, int] | None = values.get("region")
	source: str = values.get("video") or values.get("image") or ""
	values = {_INPUTS.get(key, key): value for key, value in values.items() if key != "region"}
	OUTPUT_DIR.mkdir(exist_ok=True)
	path: Path = OUTPUT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{values['seed']}{EXTENSION[kind]}"
	command: list[str] = [findCli(), "-M", "dgl", "--script", script]
	for key, value in {**values, "output_path": str(path)}.items():
		# DGL booleans are lowercase.
		command += ["--dgl-arg", f"{key}={str(value).lower() if isinstance(value, bool) else value}"]
	tail: collections.deque = collections.deque(maxlen=12)
	finished: threading.Event = threading.Event()
	with _lock:
		process: subprocess.Popen = subprocess.Popen(command, cwd=folder(kind, label), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)

		def watch() -> None:
			while not finished.wait(0.2):
				if stop.is_set():
					process.kill()
					return

		threading.Thread(target=watch, daemon=True).start()
		pending: str = ""
		shown: float = 0.0
		# The first progress bar after "sampling started" is sampling; later ones are tiled VAE decodes that each restart at 1, so they get one "decoding" line.
		# Bars before it belong to the text encoder and were once shown as steps.
		started: bool = False
		sampled: bool = False
		decoding: bool = False
		try:
			while chunk := process.stdout.read1(4096).decode("utf-8", "replace"):
				# Progress bars redraw with \r, log lines end with \n.
				lines: list[str] = re.split(r"[\r\n]", pending + chunk)
				pending = lines.pop()
				for line in lines:
					text: str = line.strip()
					if not text:
						continue
					# Loading and sampling bars redraw many times a second and would push the error out of the tail.
					if not _BAR.search(text):
						tail.append(text)
					started = started or "sampling started" in text
					match: re.Match | None = _STEP.search(text)
					if match is None or not started:
						continue
					if sampled and not decoding:
						decoding = True
						report(lang.tr("{0}: decoding").format(label))
					elif not sampled and (time.monotonic() - shown >= 1 or match.group(1) == match.group(2)):
						shown = time.monotonic()
						report(lang.tr("{0}: step {1} of {2}").format(label, match.group(1), match.group(2)))
					sampled = sampled or match.group(1) == match.group(2)
			process.wait()
		finally:
			finished.set()
	if stop.is_set():
		return None
	if process.returncode or not path.is_file():
		# What went wrong first, since the caller may only show the start of this.
		raise RuntimeError(f"stable-diffusion.cpp failed (exit {process.returncode}): " + " | ".join([line for line in tail if "[E]" in line or "error" in line.lower()] or tail))
	if region:
		from tools.media import _video

		_video.keepOutside(Path(source), path, region)
	return path
