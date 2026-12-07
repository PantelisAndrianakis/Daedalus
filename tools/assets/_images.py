import threading
from pathlib import Path

from PIL import Image

def checkSize(width: int, height: int) -> None:
	if min(width, height) < 1 or max(width, height) > 16384 or width * height > 24000000:
		raise ValueError("Use positive dimensions up to 16384 per side and 24 megapixels.")

def readImage(path: Path) -> Image.Image:
	if not path.is_file() or path.resolve() != path or path.stat().st_size > 32000000:
		raise ValueError(f"Expected a regular image up to 32 MB: {path}")

	with Image.open(path, formats=("PNG", "JPEG", "WEBP", "BMP", "GIF")) as source:
		checkSize(*source.size)
		return source.convert("RGBA")

def saveImage(image: Image.Image, path: Path) -> str:
	with path.open("xb") as output:
		image.save(output, format="PNG")
	return str(path)

def pack(path: Path, columns: int, stop: threading.Event, atlas: bool) -> str:
	files: list[Path] = []
	for entry in path.iterdir():
		if entry.suffix.lower() == ".png":
			files.append(entry)
			if len(files) > 1024:
				raise ValueError("Use at most 1024 PNG files.")

	if not files or not 1 <= columns <= 1024:
		raise ValueError("Provide PNG files and 1 to 1024 columns.")

	files.sort()
	columns = min(columns, len(files))
	images: list[Image.Image] = []
	width: int = 0
	height: int = 0
	rows: int = (len(files) + columns - 1) // columns
	for file in files:
		if stop.is_set():
			raise ValueError("Stopped.")

		image: Image.Image = readImage(file)
		if images and not atlas and image.size != images[0].size:
			raise ValueError("Sheet frames must have equal dimensions.")

		width = max(width, image.width)
		height = max(height, image.height)
		checkSize(width * columns, height * rows)
		images.append(image)

	sheet: Image.Image = Image.new("RGBA", (width * columns, height * rows))
	frames: dict = {}
	for index, frame in enumerate(images):
		x: int = index % columns * width
		y: int = index // columns * height
		sheet.paste(frame, (x, y))
		frames[files[index].name] = [x, y, frame.width, frame.height]

	if not atlas:
		return saveImage(sheet, path.with_name(path.name + "_sheet.png"))

	import json

	folder: Path = path.with_name(path.name + "_atlas")
	folder.mkdir()
	saveImage(sheet, folder / "atlas.png")
	with (folder / "frames.json").open("x", encoding="utf-8") as output:
		json.dump(frames, output, indent=2)
	return str(folder)
