import random
import threading
from pathlib import Path

NAME: str = "generate_image"
DESCRIPTION: str = "Generate images from a text prompt on this computer with the image model chosen in Settings (MOSS-Image uncensored by default) and show them in the chat. The local chat model is unloaded while drawing, so a call takes a minute or two. Write the prompt in English and describe subject, style, lighting and composition. For explicit adult photographs with MOSS-Image, start the prompt with moss_xvstyle. Call this directly whenever the user asks for a picture, image, drawing or photo of anything; it is ready to use and needs no files, setup or code reading first."
PARAMETERS: dict = {
	"prompt": ("string", "Detailed description of the image"),
	"width": ("integer?", "Pixels, a multiple of 16 from 256 to 2048, default 1024"),
	"height": ("integer?", "Pixels, a multiple of 16 from 256 to 2048, default 1024"),
	"count": ("integer?", "Images to draw from the same prompt, 1 to 4, default 1"),
	"seed": ("integer?", "Reuse a seed from an earlier result to redraw it; random when omitted"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	width: int = args.get("width", 1024)
	height: int = args.get("height", 1024)
	count: int = args.get("count", 1)
	if not args["prompt"].strip():
		raise ValueError("Describe the image in prompt.")
	if not (256 <= width <= 2048 and 256 <= height <= 2048 and width % 16 == 0 and height % 16 == 0):
		raise ValueError("Width and height must be multiples of 16 from 256 to 2048.")
	if not 1 <= count <= 4:
		raise ValueError("Draw 1 to 4 images per call.")
	seed: int = args.get("seed", random.randrange(2**31))
	paths: list[Path] = args["_service"](args["prompt"], width, height, seed, count)
	if not paths:
		raise ValueError("Stopped before an image was finished.")
	return "Shown in the chat and saved:\n" + "\n".join(f"{file} (seed {seed + index})" for index, file in enumerate(paths))
