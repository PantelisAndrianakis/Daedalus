import threading
from pathlib import Path

NAME: str = "image_resize"
DESCRIPTION: str = "Resize an image with Lanczos sampling into a sibling _resized.png."
PARAMETERS: dict = {
	"path": ("string", "Absolute image file"),
	"width": ("integer", "Output width"),
	"height": ("integer", "Output height"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from PIL import Image
	from ._images import checkSize, readImage, saveImage

	size: tuple[int, int] = (args["width"], args["height"])
	checkSize(*size)
	return saveImage(readImage(path).resize(size, Image.Resampling.LANCZOS), path.with_name(path.stem + "_resized.png"))
