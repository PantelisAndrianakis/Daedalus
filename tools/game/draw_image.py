import threading
from pathlib import Path

from ..coding_tools import Cancelled

NAME: str = "draw_image"
DESCRIPTION: str = "Draw a transparent PNG sprite, icon or background from ordered vector primitives. Use scale 1 for pixel art or 4 for smooth edges."
PARAMETERS: dict = {
	"path": ("string", "Absolute path of a new output file. Existing files are never replaced."),
	"width": ("integer", "Canvas width in pixels"),
	"height": ("integer", "Canvas height in pixels"),
	"background": ("string?", "Background color, default transparent"),
	"scale": ("integer?", "Supersampling factor 1, 2 or 4"),
	"shapes": ("string", "JSON list of {type, xy: [x1,y1,...], fill, outline?, width?, radius?}. Types: rectangle, ellipse, polygon, line, point. Colors include #RRGGBBAA."),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from PIL import Image, ImageDraw
	import json

	width: int = args["width"]
	height: int = args["height"]
	scale: int = args.get("scale", 1)
	if path.suffix.lower() != ".png" or scale not in (1, 2, 4) or min(width, height) < 1 or width * height * scale * scale > Image.MAX_IMAGE_PIXELS:
		raise ValueError("Use a new PNG, valid dimensions and a supported scale within Pillow's pixel safety budget.")
	shapes: list = json.loads(args["shapes"])
	if not isinstance(shapes, list) or not shapes:
		raise ValueError("Provide a nonempty JSON array of shapes.")
	image = Image.new("RGBA", (width * scale, height * scale), args.get("background", "#00000000"))
	draw = ImageDraw.Draw(image)
	for shape in shapes:
		if stop.is_set():
			raise Cancelled("Drawing stopped.")
		if not isinstance(shape, dict) or not isinstance(shape.get("xy"), list) or not isinstance(shape.get("fill"), str):
			raise ValueError("Expected a shape with xy coordinates and fill color.")
		xy: list[int] = [round(float(n) * scale) for n in shape["xy"]]
		kind: str = shape.get("type", "")
		stroke: int = int(shape.get("width", 1)) * scale
		if len(xy) % 2 or not xy or not 0 < stroke <= max(image.size):
			raise ValueError("Provide coordinate pairs and a positive stroke width.")
		fill: str = shape["fill"]
		outline: str | None = shape.get("outline")
		if kind == "rectangle" and len(xy) == 4:
			draw.rounded_rectangle(xy, radius=int(shape.get("radius", 0)) * scale, fill=fill, outline=outline, width=stroke)
		elif kind == "ellipse" and len(xy) == 4:
			draw.ellipse(xy, fill=fill, outline=outline, width=stroke)
		elif kind == "polygon" and len(xy) >= 6:
			draw.polygon(xy, fill=fill, outline=outline, width=stroke)
		elif kind == "line" and len(xy) >= 4:
			draw.line(xy, fill=fill, width=stroke, joint="curve")
		elif kind == "point":
			draw.point(xy, fill=fill)
		else:
			raise ValueError("Invalid shape type or coordinate count.")
	if scale > 1:
		image = image.resize((width, height), Image.Resampling.LANCZOS)
	with path.open("xb") as stream:
		image.save(stream, "PNG")
	return f"Created {width} x {height} PNG at {path}"
