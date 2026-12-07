"""Run with Blender in background mode or register as a local add-on."""
import hmac
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

bl_info = {"name": "Daedalus Live", "author": "Daedalus", "version": (1, 0, 0), "blender": (4, 2, 0), "category": "System"}
_seen: dict[str, float] = {}

def mailbox() -> Path:
	folder: Path = Path.home() / ".daedalus" / "blender-live"
	if folder.resolve() != folder or folder.is_symlink():
		raise ValueError("Invalid Blender mailbox.")
	folder.mkdir(mode=0o700, parents=True, exist_ok=True)
	if os.name != "nt" and (folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077):
		raise ValueError("Blender mailbox must be private to the current user.")
	return folder

def envelope(nonce: str, message: dict) -> bytes:
	key: bytes = os.environ.get("DAEDALUS_BLENDER_KEY", "").encode()
	if len(key) < 32:
		raise ValueError("Set DAEDALUS_BLENDER_KEY to a shared random secret of at least 32 characters.")
	body: bytes = json.dumps(message, sort_keys=True).encode()
	return hmac.digest(key, nonce.encode() + body, "sha256") + body

def unpack(nonce: str, data: bytes) -> dict:
	message: dict = json.loads(data[32:])
	if not hmac.compare_digest(envelope(nonce, message), data):
		raise ValueError("Invalid Blender signature.")
	return message

def vector(value: Any, size: int = 3) -> list:
	if isinstance(value, str):
		value = json.loads(value)
	if type(value) != list or len(value) != size:
		raise ValueError(f"Expected a JSON array of length {size}.")
	for number in value:
		if type(number) not in (float, int) or not math.isfinite(number):
			raise ValueError("Expected finite numbers.")
	return value

def transform(obj: Any, values: dict, frame: int | None = None) -> None:
	for key in ("location", "rotation", "scale"):
		if key not in values:
			continue

		coordinates: list = vector(values[key])
		if key == "rotation":
			key = "rotation_euler"
			obj.rotation_mode = "XYZ"
			coordinates = [math.radians(angle) for angle in coordinates]
		setattr(obj, key, coordinates)
		if frame is not None:
			obj.keyframe_insert(data_path=key, frame=frame)

def finished(status: set) -> None:
	if "FINISHED" not in status:
		raise ValueError(f"Blender operation returned {status}.")

def execute(request: dict) -> str:
	import bpy

	action: str = request["name"].removeprefix("blender_")
	args: dict = request["args"]
	path: str = args["path"]
	live: bool = args.get("live", False)
	output: str = args.get("output", "")
	name: str = args.get("name", "")
	if output and os.path.lexists(output):
		raise ValueError("Output already exists.")

	if live and action != "open":
		if not bpy.data.filepath or Path(bpy.data.filepath) != Path(path):
			raise ValueError("Active project differs from requested path.")
	else:
		if live and bpy.data.is_dirty:
			raise ValueError("Save unsaved work before opening a project.")
		if args.get("create"):
			if os.path.lexists(path):
				raise ValueError("Project already exists.")
			finished(bpy.ops.wm.read_homefile(use_empty=True, load_ui=False, use_factory_startup=True))
			if live:
				finished(bpy.ops.wm.save_as_mainfile(filepath=path))
		else:
			finished(bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False))

	scene: Any = bpy.context.scene
	obj: Any = scene.objects.get(name)
	result: str = action + " completed: " + (output or name or path)
	if action == "inspect":
		objects: list = []
		for item in scene.objects:
			if name and item.name != name:
				continue
			objects.append({"name": item.name, "type": item.type, "location": list(item.location), "rotation": [math.degrees(angle) for angle in item.rotation_euler], "scale": list(item.scale), "materials": [slot.name for slot in item.material_slots]})
			if len(objects) >= 200:
				break
		return json.dumps({"objects": objects, "count": len(scene.objects), "camera": scene.camera.name if scene.camera else None, "range": [scene.frame_start, scene.frame_end], "frame": scene.frame_current})

	if action in ("modify", "animate", "material") and obj is None:
		raise ValueError("Object not found.")
	if action in ("create", "camera", "lighting"):
		if not name.strip() or name in bpy.data.objects or len(name.encode()) > 63:
			raise ValueError("Choose a unique name of 1 to 63 UTF-8 bytes.")
		if bpy.context.mode != "OBJECT":
			raise ValueError("Switch to Object Mode first.")
	if action in ("create", "camera", "lighting", "modify"):
		for key in ("location", "rotation", "scale"):
			if key in args:
				vector(args[key])

	if action in ("create", "lighting", "camera"):
		if action == "create":
			mesh: Any = bpy.ops.mesh
			operators: dict = {"cube": mesh.primitive_cube_add, "sphere": mesh.primitive_uv_sphere_add, "cylinder": mesh.primitive_cylinder_add, "plane": mesh.primitive_plane_add, "cone": mesh.primitive_cone_add, "torus": mesh.primitive_torus_add, "monkey": mesh.primitive_monkey_add}
			finished(operators[args["kind"].lower()](location=(0, 0, 0)))
		elif action == "lighting":
			if args.get("energy", 1000) < 0:
				raise ValueError("Energy cannot be negative.")
			finished(bpy.ops.object.light_add(type=args["kind"].upper(), location=(0, 0, 5)))
			bpy.context.object.data.energy = args.get("energy", 1000)
		else:
			if args.get("lens", 50) < 1:
				raise ValueError("Lens must be positive.")
			finished(bpy.ops.object.camera_add(location=(0, 0, 10)))
			scene.camera = bpy.context.object
			scene.camera.data.lens = args.get("lens", 50)
		obj = bpy.context.object
		obj.name = name
		transform(obj, args)
	elif action == "modify":
		if not {"location", "rotation", "scale"}.intersection(args):
			raise ValueError("Specify a transform.")
		transform(obj, args)
	elif action == "material":
		color: list = vector(args["color"], 4)
		metallic: float = args.get("metallic", 0) / 100
		roughness: float = args.get("roughness", 50) / 100
		if min(*color, metallic, roughness) < 0 or max(*color, metallic, roughness) > 1 or not hasattr(obj.data, "materials"):
			raise ValueError("Check color, percentages and material support.")
		material: Any = bpy.data.materials.new(name + " Material")
		material.use_nodes = True
		material.diffuse_color = color
		inputs: Any = material.node_tree.nodes.get("Principled BSDF").inputs
		inputs["Base Color"].default_value = color
		inputs["Alpha"].default_value = color[3]
		inputs["Roughness"].default_value = roughness
		inputs["Metallic"].default_value = metallic
		if obj.material_slots:
			obj.active_material = material
		else:
			obj.data.materials.append(material)
	elif action == "animate":
		frames: list = json.loads(args["frames"])
		if not isinstance(frames, list) or not frames:
			raise ValueError("Provide keyframes.")
		for entry in frames:
			if type(entry.get("frame")) != int or not {"location", "rotation", "scale"}.intersection(entry):
				raise ValueError("Each keyframe needs a frame number and transform.")
			for key in ("location", "rotation", "scale"):
				if key in entry:
					vector(entry[key])
		for entry in frames:
			transform(obj, entry, entry["frame"])
		scene.frame_set(scene.frame_current)
	elif action in ("render", "preview"):
		if not scene.camera:
			raise ValueError("Set a camera first.")
		preview: bool = action == "preview"
		width: int = args.get("width", 640 if preview else 1920)
		height: int = args.get("height", 360 if preview else 1080)
		samples: int = args.get("samples", 2 if preview else 32)
		if not (4 <= width <= 8192 and 4 <= height <= 8192 and 1 <= samples <= 1024):
			raise ValueError("Invalid dimensions or sample count.")
		render: Any = scene.render
		settings: dict = {"engine": "CYCLES", "resolution_x": width, "resolution_y": height, "resolution_percentage": 100, "filepath": output, "use_compositing": False, "use_sequencer": False, "use_border": False, "use_multiview": False}
		old: dict = {}
		for key in settings:
			old[key] = getattr(render, key)
		formatName: str = render.image_settings.file_format
		oldSamples: int = scene.cycles.samples
		device: str = scene.cycles.device
		try:
			for key, value in settings.items():
				setattr(render, key, value)
			render.image_settings.file_format = "PNG"
			scene.cycles.samples = samples
			scene.cycles.device = "CPU"
			finished(bpy.ops.render.render(write_still=True))
		finally:
			for key, value in old.items():
				setattr(render, key, value)
			render.image_settings.file_format = formatName
			scene.cycles.samples = oldSamples
			scene.cycles.device = device
	elif action == "import":
		source: str = args["source"]
		loader: Any = {".obj": bpy.ops.wm.obj_import, ".stl": bpy.ops.wm.stl_import, ".glb": bpy.ops.import_scene.gltf, ".gltf": bpy.ops.import_scene.gltf}
		finished(loader[Path(source).suffix.lower()](filepath=source))
	elif action == "export":
		extension: str = Path(output).suffix.lower()
		if extension == ".obj":
			finished(bpy.ops.wm.obj_export(filepath=output, export_materials=False))
		elif extension == ".stl":
			finished(bpy.ops.wm.stl_export(filepath=output))
		else:
			finished(bpy.ops.export_scene.gltf(filepath=output, export_format="GLB"))
	elif action == "script":
		namespace: dict = {"bpy": bpy, "__name__": "__main__"}
		exec(args["code"], namespace)
		result = str(namespace.get("result", result))[:16000]
	elif action == "undo":
		finished(bpy.ops.ed.undo())
		return result
	elif action == "save":
		if output or live:
			finished(bpy.ops.wm.save_as_mainfile(filepath=output or path))
	elif action != "open":
		raise ValueError("Unknown Blender action.")

	if "stage" in request:
		finished(bpy.ops.wm.save_as_mainfile(filepath=request["stage"], copy=True))
	elif live and action in ("modify", "animate", "material", "create", "camera", "lighting", "script", "import"):
		finished(bpy.ops.ed.undo_push(message="Daedalus " + action))
	return result

def handle(request: dict) -> dict:
	try:
		return {"result": execute(request)}
	except Exception as error:
		return {"error": f"{type(error).__name__}: {error}"}

def poll() -> float:
	folder: Path = mailbox()
	for pending in folder.glob("*.request"):
		nonce: str = pending.stem
		if len(nonce) != 32 or not nonce.isalnum() or pending.is_symlink() or not pending.is_file():
			continue
		try:
			request: dict = unpack(nonce, pending.read_bytes())
			pending.unlink()
			now: float = time.time()
			for key in list(_seen):
				if _seen[key] < now:
					del _seen[key]
			if nonce in _seen or not now < request["expires"] <= now + 15:
				continue
			_seen[nonce] = request["expires"]
			reply: dict = handle(request)
			staging: Path = pending.with_suffix(".writing")
			with staging.open("xb") as stream:
				stream.write(envelope(nonce + ".response", reply))
			staging.replace(pending.with_suffix(".response"))
			break
		except (OSError, ValueError, TypeError, KeyError):
			continue
	return 0.2

def register() -> None:
	import bpy

	envelope("test", {})
	mailbox()
	bpy.app.timers.register(poll, persistent=True)

def unregister() -> None:
	import bpy

	if bpy.app.timers.is_registered(poll):
		bpy.app.timers.unregister(poll)

if __name__ == "__main__":
	job: Path = Path(sys.argv[sys.argv.index("--") + 1])
	job.with_suffix(".result").write_text(json.dumps(handle(json.loads(job.read_text(encoding="utf-8")))), encoding="utf-8")
