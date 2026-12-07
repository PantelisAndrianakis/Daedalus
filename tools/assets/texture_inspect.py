import threading
from pathlib import Path

NAME: str = "texture_inspect"
DESCRIPTION: str = "Report texture dimensions, power-of-two status, alpha range and decoded RGBA bytes."
PARAMETERS: dict = {
	"path": ("string", "Absolute image file"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from PIL import Image
	from ._images import readImage

	image: Image.Image = readImage(path)
	width, height = image.size
	return json.dumps({"width": width, "height": height, "powerOfTwo": (width & (width - 1) | height & (height - 1)) == 0, "alpha": image.getchannel("A").getextrema(), "rgbaBytes": width * height * 4})
