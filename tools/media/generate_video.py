import random
import threading
from pathlib import Path

from . import _video

NAME: str = "generate_video"
DESCRIPTION: str = "Generate a video of any length on this computer with the video model chosen in Settings (MiniMax H3 uncensored by default, which also makes matching sound) and show its first frame in the chat. It can start from an image, continue from the last frame of a video, make the picture for a given sound or music file, or redraw a video following the prompt, all of it or only a region for corrections; sound and video inputs need MiniMax H3. The local chat model is unloaded meanwhile and each 5 seconds take several minutes. Longer videos are made in 5 second parts that come back as one file. Write the prompt in English and describe subject, motion, camera, lighting and, for MiniMax H3, the sound. Call this directly whenever the user asks for a video, clip or animation of anything; it is ready to use and needs no files, setup or code reading first."
PARAMETERS: dict = {
	"prompt": ("string", "Detailed description of the video"),
	"seconds": ("integer?", "Length in seconds, any length; the length of sound or video when given, else 3"),
	"width": ("integer?", "Pixels, a multiple of 32 from 256; the model's default when omitted, which is the fastest. Leave width and height out unless the user asks for a size: 1920x1088 takes about 12 minutes per second of video"),
	"height": ("integer?", "Pixels, a multiple of 32 from 256; the model's default when omitted"),
	"seed": ("integer?", "Reuse a seed from an earlier result to remake it; random when omitted"),
	"image": ("string?", "PNG, JPEG or BMP file to use as the first frame, cropped to fit, or a video to continue from its last frame; the prompt then describes what happens next. Images the user attached are listed with their paths"),
	"sound": ("string?", "WAV, MP3, FLAC, OGG or M4A file the video is made for: its sound is kept and the prompt describes the picture"),
	"video": ("string?", "Video to redraw following the prompt, keeping its motion and layout"),
	"strength": ("integer?", "With video, the percent of it redrawn, 1 to 100: 25 keeps the scene and redraws details, 60 loses it; default 30"),
	"region": ("string?", "With video, x,y,width,height in its pixels: only that box changes and the rest, sound included, stays exactly as it was; the prompt still describes the whole picture, with the change"),
}
IMAGE_TYPES: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".bmp")

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not args["prompt"].strip():
		raise ValueError("Describe the video in prompt.")
	for side in ("width", "height"):
		if side in args and not (args[side] >= 256 and args[side] % 32 == 0):
			raise ValueError("Width and height must be multiples of 32 from 256.")
	if args.get("video") and args.get("image"):
		raise ValueError("Give either image or video, not both.")
	inputs: dict = {}
	for key in ("image", "sound", "video"):
		if not args.get(key):
			continue
		# A relative path is read from the chat's project folder.
		source: Path = Path(args[key]) if Path(args[key]).is_absolute() or path is None else path / args[key]
		if key == "image" and source.suffix.lower() in _video.EXTENSIONS:
			source = _video.lastFrame(source)
		allowed: tuple[str, ...] = {"image": IMAGE_TYPES, "sound": _video.SOUNDS, "video": _video.EXTENSIONS}[key]
		if source.suffix.lower() not in allowed or not source.is_file():
			raise ValueError(f"{source} is not one of {', '.join(suffix[1:].upper() for suffix in allowed)}.")
		inputs[key] = str(source.resolve())
	# Sound and video set the length unless seconds says otherwise: the whole seconds the file fully covers.
	known: str = inputs.get("video") or inputs.get("sound") or ""
	seconds: int = args.get("seconds") or (max(1, int(_video.length(Path(known)))) if known else 3)
	if seconds < 1:
		raise ValueError("Make videos of 1 second or more.")
	strength: int = args.get("strength", 30)
	if not 1 <= strength <= 100:
		raise ValueError("Strength is a percent from 1 to 100.")
	if "video" in inputs:
		inputs["strength"] = strength / 100
	if args.get("region"):
		if "video" not in inputs:
			raise ValueError("A region corrects part of a video; give the video too.")
		inputs["region"] = _video.parseRegion(args["region"])
	seed: int = args.get("seed", random.randrange(2**31))
	paths: list[Path] = args["_service"](args["prompt"], args.get("width"), args.get("height"), seconds, seed, inputs)
	if not paths:
		raise ValueError("Stopped before the video was finished.")
	return f"Saved {paths[0]} (seed {seed}). Its first frame is shown in the chat; the user can select it to play the video."
