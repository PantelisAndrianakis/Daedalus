import threading
from pathlib import Path

NAME: str = "terrain_generate"
DESCRIPTION: str = "Generate a seeded grayscale PNG terrain heightmap from four scales of interpolated noise."
PARAMETERS: dict = {
	"path": ("string", "Absolute unused .png output file"),
	"width": ("integer", "Width in pixels, 2 to 4096"),
	"height": ("integer", "Height in pixels, 2 to 4096"),
	"seed": ("integer", "Random seed"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import random
	from PIL import Image
	from ._images import saveImage

	size: tuple[int, int] = (args["width"], args["height"])
	if path.suffix.lower() != ".png" or min(size) < 2 or max(size) > 4096:
		raise ValueError("Choose a PNG with dimensions from 2 to 4096.")

	rng: random.Random = random.Random(args["seed"])
	terrain: Image.Image = Image.new("L", size)
	weight: int = 0
	for scale in (32, 16, 8, 4):
		if stop.is_set():
			raise ValueError("Stopped.")

		noise: Image.Image = Image.frombytes("L", (scale, scale), rng.randbytes(scale * scale))
		weight += scale
		terrain = Image.blend(terrain, noise.resize(size, Image.Resampling.BICUBIC), scale / weight)
	return saveImage(terrain, path)
