import bz2
import gzip
import lzma
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Callable

from ..coding_tools import Cancelled, WINDOWS

NAME: str = "extract_archive"
DESCRIPTION: str = "Extract an archive into a new or empty folder and list what came out. Built in: zip (and zip based files such as jar, whl or epub), tar, tar.gz, tgz, tar.bz2, tar.xz and single gz, bz2 or xz files. 7z, rar, iso, cab, zst and others use 7-Zip when installed, otherwise bsdtar (part of Windows 10 and later; libarchive-tools on Linux). Never overwrites and refuses entries that point outside the folder."
PARAMETERS: dict = {
	"path": ("string", "Absolute archive file"),
	"destination": ("string?", "Absolute new or empty folder. Defaults to a folder named after the archive, next to it"),
}
SINGLE: dict = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open, ".lzma": lzma.open}
LISTED: int = 50

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not path.is_file():
		raise ValueError("Expected an archive file.")

	destination: Path = Path(args["destination"]) if args.get("destination") else path.with_name(baseName(path.name))
	created: bool = not destination.exists()
	if not created and (not destination.is_dir() or any(destination.iterdir())):
		raise ValueError(f"{destination} already exists and is not an empty folder.")

	destination.mkdir(parents=True, exist_ok=True)
	root: Path = destination.resolve()
	suffix: str = path.suffix.lower()
	try:
		if zipfile.is_zipfile(path):
			extractZip(path, root, stop)
		elif tarfile.is_tarfile(path):
			extractTar(path, root, stop)
		elif suffix in SINGLE:
			decompress(SINGLE[suffix], path, root / path.stem, stop)
		else:
			extractExternal(path, root, stop)
		files: list[str] = listFiles(root)
	except BaseException:
		# Nothing half extracted stays behind; a folder that was already there stays, empty as it was.
		shutil.rmtree(root, ignore_errors=True)
		if not created:
			root.mkdir(exist_ok=True)
		raise

	return f"Extracted {len(files)} files to {root}\n" + "\n".join(files[:LISTED]) + (f"\n... and {len(files) - LISTED} more" if len(files) > LISTED else "")

def baseName(name: str) -> str:
	stem: str = Path(name).stem.removesuffix(".tar")
	return stem if stem and stem != name else name + "_extracted"

def inside(root: Path, name: str) -> None:
	target: Path = (root / name).resolve()
	if target != root and root not in target.parents:
		raise ValueError(f"Refused {name}: it points outside the folder.")

def extractZip(path: Path, root: Path, stop: threading.Event) -> None:
	with zipfile.ZipFile(path) as archive:
		for info in archive.infolist():
			if stop.is_set():
				raise Cancelled("Stopped.")
			inside(root, info.filename)
			archive.extract(info, root)

def extractTar(path: Path, root: Path, stop: threading.Event) -> None:
	# Python 3.10.12 and later also strip setuid bits and unsafe links with the data filter.
	options: dict = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
	with tarfile.open(path) as archive:
		for member in archive:
			if stop.is_set():
				raise Cancelled("Stopped.")
			inside(root, member.name)
			if member.issym():
				inside(root, str(Path(member.name).parent / member.linkname))
			elif member.islnk():
				inside(root, member.linkname)
			elif not member.isfile() and not member.isdir():
				continue
			archive.extract(member, root, **options)

def decompress(opener: Callable, path: Path, target: Path, stop: threading.Event) -> None:
	with opener(path, "rb") as source, open(target, "xb") as output:
		while chunk := source.read(1 << 20):
			if stop.is_set():
				raise Cancelled("Stopped.")
			output.write(chunk)

def extractExternal(path: Path, root: Path, stop: threading.Event) -> None:
	sevenZip: str | None = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
	if WINDOWS and not sevenZip:
		for folder in {os.environ.get("ProgramFiles", ""), os.environ.get("ProgramW6432", "")} - {""}:
			if Path(folder, "7-Zip", "7z.exe").is_file():
				sevenZip = str(Path(folder, "7-Zip", "7z.exe"))

	bsdtar: str | None = str(Path(os.environ["SystemRoot"], "System32", "tar.exe")) if WINDOWS else shutil.which("bsdtar")
	if sevenZip:
		command: list[str] = [sevenZip, "x", "-y", "-bd", f"-o{root}", str(path)]
	elif bsdtar and Path(bsdtar).is_file():
		# The bsdtar default refuses absolute names and .. by default.
		command = [bsdtar, "-x", "-f", str(path), "-C", str(root)]
	else:
		raise ValueError("This format needs 7-Zip (7z) or bsdtar. Install 7-Zip, or libarchive-tools on Linux.")

	with tempfile.TemporaryFile() as output:
		process: subprocess.Popen = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
		while process.poll() is None:
			if stop.wait(0.1):
				process.kill()
				process.wait(timeout=5)
				raise Cancelled("Stopped.")

		if process.returncode:
			output.seek(0)
			lines: list[str] = output.read().decode("utf-8", "replace").strip().splitlines()
			raise ValueError(f"{Path(command[0]).name} could not extract the archive:\n" + "\n".join(lines[-10:]))

def listFiles(root: Path) -> list[str]:
	"""Every extracted file, refusing links that lead outside the folder."""
	files: list[str] = []
	for folder, folders, names in os.walk(root):
		for name in folders + names:
			item: Path = Path(folder, name)
			if item.is_symlink():
				inside(root, str(item.relative_to(root)))
			if name in names:
				files.append(item.relative_to(root).as_posix())
	return files
