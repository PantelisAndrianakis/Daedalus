import threading
from pathlib import Path

NAME: str = "remove_background"
DESCRIPTION: str = "Make a selected RGB color transparent in a sibling _keyed.png."
PARAMETERS: dict = {
	"path": ("string", "Absolute image file"),
	"color": ("string", "Hex color #RRGGBB"),
	"tolerance": ("integer?", "Maximum per-channel difference, default 0"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import re
	from PIL import Image, ImageChops, ImageColor
	from ._images import readImage, saveImage

	tolerance: int = args.get("tolerance", 0)
	if not 0 <= tolerance <= 255 or not re.fullmatch("#[0-9a-fA-F]{6}", args["color"]):
		raise ValueError("Use #RRGGBB and tolerance 0 to 255.")

	image: Image.Image = readImage(path)
	key: Image.Image = Image.new("RGB", image.size, ImageColor.getrgb(args["color"]))
	red, green, blue = ImageChops.difference(image.convert("RGB"), key).split()
	distance: Image.Image = ImageChops.lighter(ImageChops.lighter(red, green), blue)
	mask: Image.Image = distance.point([0] * (tolerance + 1) + [255] * (255 - tolerance))
	image.putalpha(ImageChops.darker(image.getchannel("A"), mask))
	return saveImage(image, path.with_name(path.stem + "_keyed.png"))
