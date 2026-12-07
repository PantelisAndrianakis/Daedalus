"""Install pinned GitHub plugins without importing their code."""
import ast
import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import urllib.request
import weakref
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PureWindowsPath

CHUNK_SIZE: int = 1024 * 1024
EVENTS: tuple = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "PreCompact", "Stop", "SessionEnd")

def repository(url: str) -> str:
	match = re.fullmatch(r"https://github\.com/([a-zA-Z0-9][\w-]{0,38}/[a-zA-Z0-9_][\w.-]{0,99}?)(?:\.git)?/?", url.strip(), re.ASCII | re.I)
	if not match:
		raise ValueError("Use a public https://github.com/owner/repository URL.")
	return match[1]

def latest(url: str) -> str:
	request = urllib.request.Request("https://api.github.com/repos/" + repository(url) + "/commits/HEAD", headers={"User-Agent": "Daedalus-Plugins"})
	with urllib.request.urlopen(request, timeout=30) as response:
		sha: str = json.load(response)["sha"]
	if not re.fullmatch("[0-9a-f]{40}", sha):
		raise ValueError("Invalid GitHub revision.")
	return sha

def valid(name: str) -> str:
	if not re.fullmatch("[a-zA-Z0-9_][a-zA-Z0-9_-]{0,79}", name) or PureWindowsPath(name).is_reserved():
		raise ValueError("Invalid plugin or component name.")
	return name

def archiveEntries(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
	files: dict = {}
	seen: set[str] = set()
	for info in archive.infolist():
		if info.orig_filename != info.filename:
			raise ValueError("Unsafe archive filename.")
		parts: list[str] = info.filename.removesuffix("/").split("/")
		for part in parts:
			if not part or part.endswith((".", " ")) or re.search(r'[\\:<>"|?*\x00-\x1f]', part) or PureWindowsPath(part).is_reserved():
				raise ValueError("Unsafe archive path.")
		if info.is_dir():
			continue
		path: str = "/".join(parts[1:])
		if not path or path.casefold() in seen or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
			raise ValueError("Unsafe or duplicate plugin entry.")
		seen.add(path.casefold())
		files[path] = info
	return files

def digest(files: dict, archive: zipfile.ZipFile | None = None) -> str:
	hashValue = hashlib.sha256()
	for name in sorted(files):
		fileHash = hashlib.sha256()
		with (archive.open(files[name]) if archive else files[name].open("rb")) as source:
			while block := source.read(CHUNK_SIZE):
				fileHash.update(block)
		hashValue.update(name.encode() + b"\0" + fileHash.digest())
	return hashValue.hexdigest()

def document(data: bytes) -> tuple[str, str]:
	text: str = data.decode("utf-8-sig").replace("\r\n", "\n")
	if text.startswith("---\n") and "\n---\n" in text:
		header, text = text[4:].split("\n---\n", 1)
		match = re.search(r"(?m)^description:[ \t]*(.*)$", header)
		if match:
			return match[1][:240], text.strip()
	return text.strip().split("\n")[0][:160], text.strip()

def revisionPermissions(item: dict, current: dict) -> list[str]:
	grants: set[str] = set(item["permissions"])
	for key in current["available"]:
		if key in current["permissions"] and key in item["available"]:
			grants.add(key)
		else:
			grants.discard(key)
	return sorted(grants)

if os.name == "nt":
	# Windows cancels directory notifications when the thread that requested them exits.
	_watchThread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="plugin-watch")
	_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
	_kernel.FindFirstChangeNotificationW.argtypes = (ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint32)
	_kernel.FindFirstChangeNotificationW.restype = ctypes.c_void_p
	_kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
	_kernel.WaitForSingleObject.restype = ctypes.c_uint32
	_kernel.FindCloseChangeNotification.argtypes = (ctypes.c_void_p,)
	CHANGE_FILTER: int = 0x01 | 0x02 | 0x04 | 0x08 | 0x10 | 0x40 | 0x100
	WAIT_TIMEOUT: int = 258

class _Verification:
	def __init__(self, root: Path, expected: str):
		self.expected: str = expected
		self.snapshot: dict = {}
		self.handle: int | None = None
		if os.name == "nt":
			# Windows creation times cannot detect a rewrite with a restored modification time.
			handle: int = _watchThread.submit(_kernel.FindFirstChangeNotificationW, str(root), True, CHANGE_FILTER).result()
			if handle and handle != ctypes.c_void_p(-1).value:
				self.handle = handle
				weakref.finalize(self, _kernel.FindCloseChangeNotification, handle)

	def unchanged(self) -> bool:
		if os.name != "nt":
			return True
		if self.handle is None:
			return False
		return _kernel.WaitForSingleObject(self.handle, 0) == WAIT_TIMEOUT

class Manager:
	def __init__(self, root: Path):
		self.root: Path = root.absolute()
		self.index: Path = self.root / "plugins.json"
		self.sessions: dict = {}
		self.openSessions: set[tuple[str, str, str]] = set()
		self.edits: dict[str, set[Path]] = {}
		self._lock = threading.RLock()
		self._verified: dict[Path, _Verification] = {}

	def records(self) -> dict:
		if self.root.resolve() != self.root or self.index.is_symlink():
			raise ValueError("Plugin storage must be a local directory without links.")
		if not self.index.exists():
			return {}
		data = json.loads(self.index.read_text(encoding="utf8"))
		if not isinstance(data, dict):
			raise ValueError("Invalid plugin registry.")
		return data

	def save(self, records: dict) -> None:
		with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=self.root, delete=False) as file:
			json.dump(records, file, indent="\t", ensure_ascii=False)
			file.flush()
			os.fsync(file.fileno())
		os.replace(file.name, self.index)
		self.sessions.clear()
		self._verified.clear()

	def hookOptions(self, item: dict) -> None:
		if not any(key.startswith("hook:") for key in item["available"]):
			return
		root: Path = self.folder(item)
		path: Path = root / "hooks" / "hooks.json"
		if not path.is_file() or path.resolve() != path:
			return
		hooks: dict = json.loads(path.read_text(encoding="utf-8-sig"))["hooks"]
		for event in EVENTS:
			key: str = "hook:" + event
			if event in hooks and key not in item["available"]:
				item["available"].append(key)
				item["components"].append(key)
				item["entries"][key] = ["hooks/hooks.json", event]

	def list(self) -> list[dict]:
		return [dict(item, previous=bool(item.get("previous"))) for item in self.records().values()]

	def check(self, name: str) -> str:
		return latest(self.records()[name]["url"])

	def prepare(self, url: str) -> dict:
		repo: str = repository(url)
		url = "https://github.com/" + repo
		sha: str = latest(url)
		request = urllib.request.Request(f"https://codeload.github.com/{repo}/zip/{sha}", headers={"User-Agent": "Daedalus-Plugins"})
		# Keep the pinned archive open across the approval dialog without holding its contents in RAM.
		payload = tempfile.TemporaryFile()
		with urllib.request.urlopen(request, timeout=30) as response:
			shutil.copyfileobj(response, payload, CHUNK_SIZE)
		archive = zipfile.ZipFile(payload)
		files: dict = archiveEntries(archive)
		if sum(info.file_size for info in files.values()) > shutil.disk_usage(self.root.parent).free:
			raise ValueError("Insufficient disk space for the extracted plugin.")
		manifest: dict = {}
		for path in ("daedalus-plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".cursor-plugin/plugin.json", ".kimi-plugin/plugin.json", "plugin.json"):
			if path in files:
				manifest = json.loads(archive.read(files[path]))
				break
		if not isinstance(manifest, dict) or not isinstance(manifest.get("name"), str):
			raise ValueError("No supported plugin manifest with a name.")
		name: str = valid(manifest["name"]).lower()
		old = self.records().get(name)
		if old and old["url"].lower() != url.lower():
			raise ValueError("A different repository already owns this name.")
		components: dict = {}
		available: list[str] = []
		for path in files:
			match = re.fullmatch(r"(skills)/([^/]+)/SKILL.md|(agents|commands)/([^/]+)\.md|(tools)/([^/]+)\.py", path)
			if not match:
				continue
			kind: str = path.split("/")[0][:-1]
			key: str = valid(match[2] or match[4] or match[6])
			if key.startswith("_"):
				continue
			component: str = kind + ":" + key
			data: bytes = archive.read(files[path])
			if kind == "tool":
				tree = ast.parse(data)
				if not any(isinstance(node, ast.FunctionDef) and node.name == "run" for node in tree.body):
					continue
				available.append(component)
				description = "Python tool"
				for node in tree.body:
					if isinstance(node, (ast.Assign, ast.AnnAssign)):
						target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0]
						if isinstance(target, ast.Name) and target.id in ("DESCRIPTION", "PARAMETERS"):
							description += " " + ast.unparse(node.value)[:800]
			else:
				description, body = document(data)
				if not body:
					raise ValueError("Empty plugin instructions.")
				if kind == "skill":
					available.append("always:" + key)
			components[component] = [path, description]
		if "hooks/hooks.json" in files:
			hooks = json.loads(archive.read(files["hooks/hooks.json"]))["hooks"]
			for event in EVENTS:
				if event in hooks:
					components["hook:" + event] = ["hooks/hooks.json", event]
					available.append("hook:" + event)
		if name == "bofad" and "hooks/bofad-check.sh" in files:
			components["hook:Review"] = ["hooks/bofad-check.sh", "Review files"]
			available.append("hook:Review")
		if not components:
			raise ValueError("No supported components found.")
		return dict(name=name, url=url, sha=sha, version=str(manifest.get("version", sha[:10]))[:64], description=str(manifest.get("description", ""))[:600], enabled=True, available=available, permissions=[], previous=False, components=list(components), entries=components, digest=digest(files, archive), files=files, archive=archive)

	def folder(self, item: dict) -> Path:
		if not re.fullmatch("[0-9a-f]{40}", item["sha"]):
			raise ValueError("Invalid revision.")
		path: Path = self.root / valid(item["name"]) / item["sha"]
		if path.resolve() != path:
			raise ValueError("Unsafe plugin path.")
		return path

	def verify(self, item: dict) -> Path:
		with self._lock:
			root: Path = self.folder(item)
			expected: str = item["digest"]
			cached: _Verification | None = self._verified.pop(root, None)
			if cached is None or cached.expected != expected or not cached.unchanged():
				cached = _Verification(root, expected)

			# A notification during enumeration can mean the scan missed a new file.
			for attempt in range(2):
				rootInfo = root.stat()
				snapshot: dict = {"": (rootInfo.st_dev, rootInfo.st_ino)}
				pending: list[str] = [str(root)]
				offset: int = len(str(root)) + 1
				while pending:
					with os.scandir(pending.pop()) as entries:
						for entry in entries:
							info = entry.stat(follow_symlinks=False)
							if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or stat.S_ISLNK(info.st_mode):
								raise ValueError("Unexpected link in installed plugin.")
							if stat.S_ISDIR(info.st_mode):
								pending.append(entry.path)
							elif stat.S_ISREG(info.st_mode):
								snapshot[entry.path[offset:]] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
							else:
								raise ValueError("Unexpected file type in installed plugin.")
				if cached.handle is None or cached.unchanged():
					if cached.snapshot != snapshot or not cached.unchanged():
						files: dict = {name.replace(os.sep, "/"): root / name for name in snapshot if name}
						if digest(files) != expected:
							raise ValueError("Plugin files changed. Disable and reinstall the plugin.")
						cached.snapshot = snapshot

					if cached.handle is None and os.name == "nt":
						return root
					if cached.unchanged():
						if rootInfo.st_ino:
							self._verified[root] = cached
						return root
				if not attempt:
					cached = _Verification(root, expected)
			raise ValueError("Plugin changed during verification. Try again.")

	def install(self, prepared: dict) -> None:
		with self._lock:
			records: dict = self.records()
			item: dict = prepared.copy()
			files: dict = item.pop("files")
			archive: zipfile.ZipFile = item.pop("archive")
			name: str = item["name"]
			item["permissions"] = [key for key in item["available"] if key.startswith(("hook:", "tool:"))]
			if name == "bofad" and item["url"].lower() == "https://github.com/pantelisandrianakis/bofad" and "always:bofad" in item["available"]:
				item["permissions"].append("always:bofad")
			old = records.get(name)
			if old:
				if old["url"].lower() != item["url"].lower():
					raise ValueError("Plugin source mismatch.")
				if old["sha"] == item["sha"]:
					self.verify(old)
					return
				item["permissions"] = revisionPermissions(item, old)
				item["previous"] = dict(old, previous=False)
				item["enabled"] = old["enabled"]
			root: Path = self.folder(item)
			if not root.exists():
				root.parent.mkdir(parents=True, exist_ok=True)
				with tempfile.TemporaryDirectory(dir=root.parent) as stage:
					for path, info in files.items():
						target: Path = Path(stage, "payload", path)
						target.parent.mkdir(parents=True, exist_ok=True)
						with archive.open(info) as source, target.open("xb") as output:
							shutil.copyfileobj(source, output, CHUNK_SIZE)
					Path(stage, "payload").rename(root)
			self.verify(item)
			records[name] = item
			self.save(records)

	def configure(self, name: str, permission: str, enabled: bool) -> None:
		with self._lock:
			records: dict = self.records()
			item: dict = records[name]
			if permission.startswith("hook:") and permission not in item["available"]:
				self.verify(item)
				self.hookOptions(item)
			if permission == "enabled":
				item["enabled"] = enabled
			elif permission in item["available"]:
				grants: set = set(item["permissions"])
				if enabled:
					grants.add(permission)
				else:
					grants.discard(permission)
				item["permissions"] = sorted(grants)
			else:
				raise ValueError("Unknown permission.")
			if enabled:
				self.verify(item)
			self.save(records)

	def rollback(self, name: str) -> None:
		with self._lock:
			records: dict = self.records()
			current: dict = records[name]
			old = current["previous"]
			if not old:
				raise ValueError("No previous version.")
			self.verify(old)
			records[name] = dict(old, enabled=current["enabled"], permissions=revisionPermissions(old, current), previous=dict(current, previous=False))
			self.save(records)

	def remove(self, name: str) -> None:
		with self._lock:
			records: dict = self.records()
			item: dict = records.pop(name)
			root: Path = self.folder(item).parent
			self.save(records)
			if root.is_dir():
				for folder in root.iterdir():
					if re.fullmatch("[0-9a-f]{40}", folder.name) and folder.resolve() == folder and folder.is_dir():
						shutil.rmtree(folder)
				if not any(root.iterdir()):
					root.rmdir()
