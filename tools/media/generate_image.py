import random
import threading
from pathlib import Path

from . import _video

NAME: str = "generate_image"
DESCRIPTION: str = "Generate images from a text prompt on this computer with the image model chosen in Settings (MOSS-Image uncensored by default) and show them in the chat. With image, it redraws that picture following the prompt instead of starting from noise; add region to correct only part of it. The local chat model is unloaded while drawing, so a call takes a minute or two. Write the prompt in English and describe subject, style, lighting and composition. For explicit adult photographs with MOSS-Image, start the prompt with moss_xvstyle. Call this directly whenever the user asks for a picture, image, drawing or photo of anything; it is ready to use and needs no files, setup or code reading first."
PARAMETERS: dict = {
	"prompt": ("string", "Detailed description of the image"),
	"width": ("integer?", "Pixels, a multiple of 16 from 256, default 1024"),
	"height": ("integer?", "Pixels, a multiple of 16 from 256, default 1024"),
	"count": ("integer?", "Images to draw from the same prompt, 1 to 4, default 1"),
	"seed": ("integer?", "Reuse a seed from an earlier result to redraw it; random when omitted"),
	"image": ("string?", "PNG, JPEG or BMP file to start from, cropped to fit; width and height then default to its shape at about 1024x1024. Images the user attached are listed with their paths"),
	"strength": ("integer?", "With image, the percent of it redrawn, 1 to 100: low keeps the picture and changes details, high follows the prompt more; default 60"),
	"region": ("string?", "With image, x,y,width,height in its pixels: only that box changes and the rest stays exactly as it was, for corrections such as fixing a hand or a face; the prompt still describes the whole picture, with the change"),
}
IMAGE_TYPES: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".bmp")

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	side: dict[str, int] = {"width": 1024, "height": 1024}
	image: str = ""
	if args.get("image"):
		# A relative path is read from the chat's project folder.
		source: Path = Path(args["image"]) if Path(args["image"]).is_absolute() or path is None else path / args["image"]
		if source.suffix.lower() not in IMAGE_TYPES or not source.is_file():
			raise ValueError(f"{source} is not a PNG, JPEG or BMP file.")
		image = str(source.resolve())
		from PIL import Image

		with Image.open(source) as picture:
			# Same area as 1024x1024 in the picture's shape, rounded to multiples of 16.
			scale: float = (1024 * 1024 / (picture.width * picture.height)) ** 0.5
			side = {"width": max(256, round(picture.width * scale / 16) * 16), "height": max(256, round(picture.height * scale / 16) * 16)}
	width: int = args.get("width", side["width"])
	height: int = args.get("height", side["height"])
	strength: int = args.get("strength", 60)
	count: int = args.get("count", 1)
	if not args["prompt"].strip():
		raise ValueError("Describe the image in prompt.")
	if not (width >= 256 and height >= 256 and width % 16 == 0 and height % 16 == 0):
		raise ValueError("Width and height must be multiples of 16 from 256.")
	if not 1 <= strength <= 100:
		raise ValueError("Strength is a percent from 1 to 100.")
	if not 1 <= count <= 4:
		raise ValueError("Draw 1 to 4 images per call.")
	inputs: dict = {"image": image, "strength": strength / 100} if image else {}
	if args.get("region"):
		if not image:
			raise ValueError("A region corrects part of an image; give the image too.")
		inputs["region"] = _video.parseRegion(args["region"])
	seed: int = args.get("seed", random.randrange(2**31))
	paths: list[Path] = args["_service"](args["prompt"], width, height, seed, count, inputs)
	if not paths:
		raise ValueError("Stopped before an image was finished.")
	return "Shown in the chat and saved:\n" + "\n".join(f"{file} (seed {seed + index})" for index, file in enumerate(paths))
