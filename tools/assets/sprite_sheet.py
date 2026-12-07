import threading
from pathlib import Path

NAME: str = "sprite_sheet"
DESCRIPTION: str = "Pack sorted equal-size PNGs into a sibling sheet or split a sheet into a sibling frames folder."
PARAMETERS: dict = {
	"path": ("string", "Absolute PNG folder for pack or image file for split"),
	"action": ("string", "pack or split"),
	"columns": ("integer", "Number of columns"),
	"rows": ("integer?", "Required for split"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from PIL import Image
	from ._images import pack, readImage, saveImage

	columns: int = args["columns"]
	if args["action"] == "pack":
		return pack(path, columns, stop, False)

	rows: int = args.get("rows", 0)
	if args["action"] != "split" or min(columns, rows) < 1 or columns * rows > 1024:
		raise ValueError("Use split with positive rows and columns for up to 1024 frames.")

	image: Image.Image = readImage(path)
	if image.width % columns or image.height % rows:
		raise ValueError("The grid must divide the image exactly.")

	width: int = image.width // columns
	height: int = image.height // rows
	folder: Path = path.with_name(path.stem + "_frames")
	folder.mkdir()
	for index in range(rows * columns):
		if stop.is_set():
			raise ValueError("Stopped.")

		x: int = index % columns * width
		y: int = index // columns * height
		saveImage(image.crop((x, y, x + width, y + height)), folder / f"{index:04}.png")
	return str(folder)
