import random
import threading
from pathlib import Path

NAME: str = "generate_video"
DESCRIPTION: str = "Generate a short video from a text prompt, optionally starting from an image, on this computer with the video model chosen in Settings (MiniMax H3 uncensored by default, which also makes matching sound) and show its first frame in the chat. The local chat model is unloaded meanwhile and a call takes several minutes. Write the prompt in English and describe subject, motion, camera, lighting and, for MiniMax H3, the sound. Call this directly whenever the user asks for a video, clip or animation of anything; it is ready to use and needs no files, setup or code reading first."
PARAMETERS: dict = {
	"prompt": ("string", "Detailed description of the video"),
	"seconds": ("integer?", "Length, 1 to 5 seconds, default 3"),
	"width": ("integer?", "Pixels, a multiple of 32 from 256 to 1280; the model's default when omitted"),
	"height": ("integer?", "Pixels, a multiple of 32 from 256 to 1280; the model's default when omitted"),
	"seed": ("integer?", "Reuse a seed from an earlier result to remake it; random when omitted"),
	"image": ("string?", "PNG, JPEG or BMP file to use as the first frame, cropped to fit; the prompt then describes what happens next"),
}
IMAGE_TYPES: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".bmp")

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	seconds: int = args.get("seconds", 3)
	if not args["prompt"].strip():
		raise ValueError("Describe the video in prompt.")
	if not 1 <= seconds <= 5:
		raise ValueError("Make videos of 1 to 5 seconds.")
	for side in ("width", "height"):
		if side in args and not (256 <= args[side] <= 1280 and args[side] % 32 == 0):
			raise ValueError("Width and height must be multiples of 32 from 256 to 1280.")
	image: str = ""
	if args.get("image"):
		# A relative path is read from the chat's project folder.
		source: Path = Path(args["image"]) if Path(args["image"]).is_absolute() or path is None else path / args["image"]
		if source.suffix.lower() not in IMAGE_TYPES or not source.is_file():
			raise ValueError(f"{source} is not a PNG, JPEG or BMP file.")
		image = str(source.resolve())
	seed: int = args.get("seed", random.randrange(2**31))
	paths: list[Path] = args["_service"](args["prompt"], args.get("width"), args.get("height"), seconds, seed, image)
	if not paths:
		raise ValueError("Stopped before the video was finished.")
	return f"Saved {paths[0]} (seed {seed}). Its first frame is shown in the chat; the user can select it to play the video."
