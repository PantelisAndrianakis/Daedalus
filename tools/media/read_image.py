import threading
from pathlib import Path

NAME: str = "read_image"
DESCRIPTION: str = "Ask the local vision model to inspect an image. Requires a running multimodal llama.cpp server."
PARAMETERS: dict = {
	"path": ("string", "Absolute image file"),
	"question": ("string", "What to inspect"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import base64
	import io
	from PIL import Image, ImageOps

	if not path.is_file() or path.stat().st_size > 20000000:
		raise ValueError("Choose a regular image up to 20 MB.")

	with Image.open(path, formats=("PNG", "JPEG", "WEBP", "GIF", "BMP")) as image:
		if image.width * image.height > 24000000:
			raise ValueError("Image exceeds 24 megapixels.")
		image.thumbnail((1536, 1536))
		buffer: io.BytesIO = io.BytesIO()
		ImageOps.exif_transpose(image).convert("RGB").save(buffer, format="PNG")

	if stop.is_set():
		raise ValueError("Stopped.")
	return args["_service"](args["question"], base64.b64encode(buffer.getvalue()).decode("ascii"))
