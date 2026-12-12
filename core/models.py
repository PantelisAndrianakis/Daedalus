"""Validate Hugging Face repositories, inspect GGUF files and prepare weights."""
import json
import os
import re
import struct
import urllib.request
from urllib.parse import quote, unquote, urlsplit
from pathlib import Path
from typing import BinaryIO

from core.config import EventQueue, HERE, SPLIT_RE, validComponent
from core.downloads import download

def hfHeaders() -> dict[str, str]:
	"""Authorization for gated repos, from HF_TOKEN or the token saved by `hf auth login`."""
	token: str = os.environ.get("HF_TOKEN", "")
	tokenPath: str = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "token")
	if not token and os.path.exists(tokenPath):
		with open(tokenPath, "r", encoding="utf-8") as f:
			token = f.read().strip()
	return {"Authorization": f"Bearer {token}"} if token else {}

def parseRepo(value: str) -> tuple[str, str]:
	value = value.strip()
	if value.startswith(("huggingface.co/", "www.huggingface.co/", "hf.co/")):
		value = "https://" + value
	url = urlsplit(value)
	if url.scheme and (url.scheme != "https" or url.netloc.lower() not in ("huggingface.co", "www.huggingface.co", "hf.co")):
		raise ValueError("Paste an HTTPS Hugging Face model URL or owner/model.")

	parts: list[str] = unquote(url.path).rstrip("/").removeprefix("/").split("/")
	if len(parts) < 2 or (url.netloc and not url.scheme) or parts[0] in ("datasets", "spaces", "api") or any(not validComponent(part) for part in parts):
		raise ValueError("Expected a model repository.")
	if any(not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", part) for part in parts[:2]):
		raise ValueError("Invalid repository name.")

	file: str = ""
	if len(parts) > 2:
		if len(parts) < 4 or parts[2] not in ("tree", "blob", "resolve") or parts[3] != "main":
			raise ValueError("Use the repository URL or a link on its main branch.")
		if parts[2] != "tree":
			file = "/".join(parts[4:])
			if not file.lower().endswith(".gguf"):
				raise ValueError("Choose a GGUF file.")
	return "/".join(parts[:2]), file

def safeFiles(files: dict) -> dict[str, int]:
	result: dict[str, int] = {}
	for name, size in files.items():
		if name.lower().endswith(".gguf") and all(validComponent(part) for part in name.split("/")):
			result[name] = size if type(size) is int and size > 0 else 0
	return result

def repoFiles(repo: str) -> dict[str, int]:
	repo, _ = parseRepo(repo)
	with urllib.request.urlopen(urllib.request.Request(f"https://huggingface.co/api/models/{repo}?blobs=true", headers=hfHeaders()), timeout=60) as response:
		return safeFiles({item["rfilename"]: item.get("size", 0) for item in json.load(response)["siblings"]})

def lookupModel(kind: str, repo: str, file: str) -> dict:
	"""What a models.json entry needs beyond its name, read from Hugging Face: the file and size of an embedding model, or the pinned revision and size of a speech, image or video model."""
	repo, _ = parseRepo(repo)
	with urllib.request.urlopen(urllib.request.Request(f"https://huggingface.co/api/models/{repo}?blobs=true", headers=hfHeaders()), timeout=60) as response:
		info: dict = json.load(response)
	sizes: dict[str, int] = {item["rfilename"]: item.get("size") or 0 for item in info["siblings"]}
	if kind == "embedding":
		# Only files at the top of the repository: the entry stores a bare file name.
		choices: list[str] = [name for name in safeFiles(sizes) if "/" not in name]
		if not choices:
			raise ValueError("This repository holds no GGUF file.")
		if file not in choices:
			if file or len(choices) > 1:
				raise ValueError("Fill in the GGUF file with one of: " + ", ".join(choices[:12]))
			file = choices[0]
		return {"file": file, "download_gb": round(sizes[file] / 1e9, 3)}
	if kind in ("image", "video"):
		# stable-diffusion.cpp runs the workflow.dgl of the repository; without one there is nothing to run.
		if "workflow.dgl" not in sizes:
			raise ValueError("Not a Daedalus image or video model: the repository needs a workflow.dgl, as the built-in models have.")
		licence: object = (info.get("cardData") or {}).get("license")
		return {"revision": info["sha"], "license": licence if isinstance(licence, str) else "see the repository", "download_gb": round(sum(sizes.values()) / 1e9, 1), "min_vram_gb": 0, "min_ram_gb": 0}
	if "model.bin" not in sizes or "config.json" not in sizes:
		raise ValueError("Not a CTranslate2 Whisper model: the repository needs model.bin and config.json.")
	return {"revision": info["sha"], "download_gb": round(sum(sizes.values()) / 1e9, 3)}

def isMmproj(name: str) -> bool:
	return "mmproj" in os.path.basename(name).lower()

def modelChoices(files: dict[str, int]) -> list[str]:
	"""Model files to offer: skip projectors and later parts of split models."""
	choices: list[str] = []
	for name in sorted(files):
		match: re.Match | None = SPLIT_RE.search(name)
		if not isMmproj(name) and (match is None or match.group(1) == "00001"):
			choices.append(name)
	return choices

def splitParts(name: str) -> list[str]:
	"""All files of a split model (-00001-of-00003.gguf ...), or just the file itself."""
	match: re.Match | None = SPLIT_RE.search(name)
	if match is None:
		return [name]
	count: int = int(match.group(2))
	return [name[:match.start()] + f"-{i:05d}-of-{count:05d}.gguf" for i in range(1, count + 1)]

# GGUF metadata value types: fixed sizes for scalars, 8 = string, 9 = array.
GGUF_SIZES: dict[int, int] = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

def ggufContextLength(path: str) -> int:
	"""The model's trained context (<arch>.context_length) from the GGUF header, or 0 if unknown."""
	return ggufNumber(path, "context_length")

def ggufNumber(path: str, name: str) -> int:
	"""A whole number the GGUF header stores as <arch>.<name>, or 0 if it is not there."""
	try:
		with open(path, "rb") as f:
			if f.read(4) != b"GGUF":
				return 0
			f.read(4 + 8)  # Version and tensor count.
			arch: str = ""
			for _ in range(struct.unpack("<Q", f.read(8))[0]):
				key: str = f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")
				valueType: int = struct.unpack("<I", f.read(4))[0]
				if key == "general.architecture" and valueType == 8:
					arch = f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8")
				elif key == f"{arch}.{name}" and valueType in (4, 10):
					return struct.unpack("<I" if valueType == 4 else "<Q", f.read(GGUF_SIZES[valueType]))[0]
				else:
					skipGgufValue(f, valueType)
	except (OSError, struct.error, KeyError):
		pass
	return 0

def skipGgufValue(f: BinaryIO, valueType: int) -> None:
	if valueType == 8:
		f.seek(struct.unpack("<Q", f.read(8))[0], 1)
	elif valueType == 9:
		itemType: int = struct.unpack("<I", f.read(4))[0]
		count: int = struct.unpack("<Q", f.read(8))[0]
		if itemType in GGUF_SIZES:
			f.seek(GGUF_SIZES[itemType] * count, 1)
		else:
			for _ in range(count):
				skipGgufValue(f, itemType)
	else:
		f.seek(GGUF_SIZES[valueType], 1)

def repoDir(modelsDir: str, repo: str) -> str:
	return os.path.join(HERE, modelsDir, repo.replace("/", "__"))  # An absolute modelsDir replaces HERE

def missingModel(settings: dict) -> list[str]:
	wanted: list[str] = splitParts(settings["model_file"])
	if settings["mmproj_file"] and settings["load_vision"]:
		wanted.append(settings["mmproj_file"])
	folder: Path = Path(repoDir(settings["models_dir"], settings["repo"]))
	return [name for name in wanted if not (folder / name).is_file()]

def ensureModel(settings: dict, log: EventQueue, files: dict[str, int] | None = None) -> None:
	missing: list[str] = missingModel(settings)
	if not missing:
		return
	if not files or any(name not in files for name in missing):
		raise ValueError("Choose a model to download in Settings.")

	folder: Path = Path(repoDir(settings["models_dir"], settings["repo"])).resolve()
	for name in missing:
		target: Path = folder / name
		if target.resolve() != target or not target.is_relative_to(folder) or Path(str(target) + ".part").is_symlink():
			raise ValueError("Unsafe model file path.")
		download(f"https://huggingface.co/{settings['repo']}/resolve/main/{quote(name)}", str(target), files[name], hfHeaders(), log)
