import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

from ._bridge import envelope, mailbox, unpack

_lock: threading.Lock = threading.Lock()

def digest(path: Path) -> str:
	checksum = hashlib.sha256()
	with path.open("rb") as stream:
		while chunk := stream.read(1048576):
			checksum.update(chunk)
	return checksum.hexdigest()

def invoke(name: str, path: Path, args: dict, stop: threading.Event) -> str:
	if path.suffix.lower() != ".blend":
		raise ValueError("Use an absolute .blend path.")

	create: bool = args.get("create", False)
	if create and path.exists():
		raise ValueError("Project already exists.")
	if not create and not path.is_file():
		raise ValueError("Project does not exist.")

	for key in ("source", "output"):
		if key not in args:
			continue

		target: Path = Path(args[key])
		if not target.is_absolute() or target.resolve() != target or target.is_symlink() or not target.parent.is_dir():
			raise ValueError("Use an absolute path without links in an existing directory.")
		if os.name == "nt" and (target.drive.startswith("\\\\") or target.is_reserved() or ":" in str(target)[2:]):
			raise ValueError("Use a local drive path.")
		if key == "source" and not target.is_file():
			raise ValueError("Missing source model.")
		if key == "output" and target.exists():
			raise ValueError("Choose a new output path.")

		extensions: tuple = {"blender_save": (".blend",), "blender_import": (".glb", ".gltf", ".obj", ".stl"), "blender_export": (".glb", ".obj", ".stl")}.get(name, (".png",))
		if target.suffix.lower() not in extensions:
			raise ValueError(f"Expected one of {extensions}.")

	request: dict = {"name": name, "args": args}
	with _lock:
		if stop.is_set():
			raise ValueError("Stopped.")

		if args.get("live"):
			folder: Path = mailbox()
			nonce: str = uuid.uuid4().hex
			pending: Path = folder / (nonce + ".request")
			response: Path = pending.with_suffix(".response")
			request["expires"] = time.time() + 15
			staging: Path = pending.with_suffix(".tmp")
			with staging.open("xb") as stream:
				stream.write(envelope(nonce, request))
			staging.replace(pending)
			try:
				deadline: float = time.monotonic() + 600
				while not response.is_file():
					if stop.wait(0.1) or time.monotonic() >= deadline or (pending.exists() and time.time() >= request["expires"]):
						raise ValueError("Live request stopped or timed out. Check Blender before retrying an action already in progress.")

				reply: dict = unpack(nonce + ".response", response.read_bytes())
			finally:
				pending.unlink(missing_ok=True)
				response.unlink(missing_ok=True)
		else:
			backup: Path = path.with_suffix(".daedalus-undo")
			if name == "blender_undo":
				if backup.is_symlink() or not backup.is_dir() or backup.resolve() != backup:
					raise ValueError("No background undo available.")

				previous: Path = backup / "previous.blend"
				if previous.is_symlink() or (backup / "hashes").read_text() != digest(path) + digest(previous):
					raise ValueError("Project or backup changed since the last edit.")
				previous.replace(path)
				return "Restored the previous project."

			executable: str | None = os.environ.get("DAEDALUS_BLENDER") or shutil.which("blender")
			if not executable:
				for candidate in sorted(Path(os.environ.get("ProgramFiles", "/nonexistent")).glob("Blender Foundation/Blender */blender.exe"), reverse=True):
					executable = str(candidate)
					break
			if not executable:
				raise ValueError("Install Blender or set DAEDALUS_BLENDER to its absolute executable path.")

			with tempfile.TemporaryDirectory() as directory:
				job: Path = Path(directory) / "job.json"
				result: Path = job.with_suffix(".result")
				save: bool = name not in ("blender_inspect", "blender_export", "blender_render", "blender_preview", "blender_open") or create
				stage: Path = path.with_name("." + uuid.uuid4().hex + ".blend")
				if save and "output" not in args:
					request["stage"] = str(stage)
				original: str = digest(path) if "stage" in request and not create else ""
				job.write_text(json.dumps(request), encoding="utf-8")
				command: list[str] = [executable, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "--python", str(Path(__file__).with_name("_bridge.py")), "--", str(job)]
				try:
					with job.with_suffix(".log").open("w+b") as log:
						process: subprocess.Popen = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
						deadline = time.monotonic() + 600
						while process.poll() is None:
							if stop.wait(0.1) or time.monotonic() >= deadline:
								process.kill()
								process.wait()
								raise ValueError("Background Blender stopped or timed out.")
						if process.returncode or not result.is_file():
							log.seek(max(0, log.tell() - 2000))
							raise ValueError("Blender failed. " + log.read().decode(errors="replace"))

					reply = json.loads(result.read_text(encoding="utf-8"))
					if "stage" in request and "error" not in reply:
						if create:
							os.link(stage, path)
						else:
							if backup.is_symlink() or backup.resolve() != backup:
								raise ValueError("Invalid backup path.")
							backup.mkdir(mode=0o700, exist_ok=True)
							with tempfile.TemporaryDirectory(dir=backup) as scratch:
								copy: Path = Path(scratch) / "previous.blend"
								shutil.copy2(path, copy)
								if digest(copy) != original or digest(path) != original:
									raise ValueError("Project changed during editing.")
								hashes: Path = copy.with_name("hashes")
								hashes.write_text(digest(stage) + original)
								copy.replace(backup / copy.name)
								hashes.replace(backup / hashes.name)
							stage.replace(path)
				finally:
					stage.unlink(missing_ok=True)

		if "error" in reply:
			raise ValueError(reply["error"])
		return str(reply["result"])
