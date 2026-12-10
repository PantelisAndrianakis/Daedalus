"""Check and install Daedalus releases while preserving user data."""
import http.client
import io
import json
import os
import shutil
import urllib.request
import zipfile
from collections.abc import Callable

from core.config import EventQueue, HERE

# Daedalus updates itself from this repo's newest commit. User data in KEEP_ON_UPDATE is never touched.
UPDATE_REPO: str = "PantelisAndrianakis/Daedalus"
REVISION_PATH: str = os.path.join(HERE, "revision.txt")
# An update.lock file marks a development folder (where Daedalus itself is written): it is never updated, and updates never create one.
KEEP_ON_UPDATE: set[str] = {"plugins", "settings.json", "models.json", "projects.json", "models", "llama.cpp", "projects", "conversations", "revision.txt", "backup", "update.lock"}

def githubJson(url: str) -> dict:
	with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "Daedalus"}), timeout=30) as response:
		return json.load(response)

def latestRevision() -> str:
	"""SHA of the newest commit on the update repo's default branch."""
	return githubJson(f"https://api.github.com/repos/{UPDATE_REPO}/commits/HEAD")["sha"]

def revisionLines(root: str) -> list[str]:
	"""revision.txt: the installed SHA, then one line per program file that revision shipped."""
	if not os.path.exists(os.path.join(root, "revision.txt")):
		return []
	with open(os.path.join(root, "revision.txt"), "r", encoding="utf-8") as f:
		return f.read().splitlines()

def localRevision(root: str) -> str:
	return (revisionLines(root) or [""])[0].strip()

def revisionZip(sha: str) -> bytes:
	with urllib.request.urlopen(urllib.request.Request(f"https://codeload.github.com/{UPDATE_REPO}/zip/{sha}", headers={"User-Agent": "Daedalus"}), timeout=300) as response:
		return response.read()

def installRevision(archive: bytes, sha: str, root: str) -> list[str]:
	"""Replace the program files in root with the ones in a GitHub source zip; returns what changed.
	Compile every Python file before replacing any. Back up each existing file before writing it.
	Files the installed revision shipped and this one dropped are moved to the backup, so no stale module stays importable."""
	files: dict[str, bytes] = {}
	with zipfile.ZipFile(io.BytesIO(archive)) as z:
		for info in z.infolist():
			# GitHub zips hold one top folder (<repo>-<sha>/); paths are taken relative to it.
			relative: str = info.filename.split("/", 1)[1] if "/" in info.filename else ""
			parts: list[str] = relative.split("/")
			if info.is_dir() or not relative or ".." in parts or parts[0] in KEEP_ON_UPDATE:
				continue
			files[relative] = z.read(info)
	if "daedalus.py" not in files:
		raise RuntimeError("the update has no daedalus.py")
	for relative, data in files.items():
		if relative.endswith(".py"):
			compile(data, relative, "exec")
	backup: str = os.path.join(root, "backup", localRevision(root) or "before-first-update")
	changed: list[str] = []
	for relative, data in files.items():
		target: str = os.path.join(root, *relative.split("/"))
		if os.path.exists(target):
			with open(target, "rb") as f:
				if f.read() == data:
					continue
			os.makedirs(os.path.dirname(os.path.join(backup, relative)), exist_ok=True)
			shutil.copy2(target, os.path.join(backup, relative))
		os.makedirs(os.path.dirname(target), exist_ok=True)
		with open(target + ".new", "wb") as f:
			f.write(data)
		os.replace(target + ".new", target)
		changed.append(relative)
	for relative in revisionLines(root)[1:]:
		pieces: list[str] = relative.split("/")
		target: str = os.path.join(root, *pieces)
		# Only paths a past update wrote: never user data, never outside root.
		if relative in files or ".." in pieces or os.path.isabs(relative) or pieces[0] in KEEP_ON_UPDATE or not os.path.isfile(target):
			continue
		os.makedirs(os.path.dirname(os.path.join(backup, relative)), exist_ok=True)
		shutil.move(target, os.path.join(backup, relative))
		changed.append(relative + " (removed)")
	with open(os.path.join(root, "revision.txt"), "w", encoding="utf-8") as f:
		f.write("\n".join([sha, *sorted(files)]))
	return changed

def checkForUpdate(root: str, log: EventQueue, confirm: Callable[[str], bool] | None = None) -> None:
	"""At launch: install the newest revision if there is one, after confirm(sha) says yes when a confirm is given. Offline or no repo is one quiet log line, never a popup."""
	if os.path.isdir(os.path.join(root, ".git")) or os.path.exists(os.path.join(root, "update.lock")):
		log.put(("log", "Update check skipped: development folder (.git or update.lock present)"))
		return
	try:
		sha: str = latestRevision()
	except urllib.error.HTTPError as e:
		log.put(("log", f"Update check: {UPDATE_REPO} not available ({e.code})"))
		return
	except (OSError, http.client.HTTPException):
		log.put(("log", "Update check skipped: offline"))
		return
	if sha == localRevision(root):
		log.put(("log", f"Daedalus is up to date ({sha[:7]})"))
		return
	# Asked before anything is downloaded or written: an update replaces files the user may have changed.
	if confirm is not None and not confirm(sha):
		log.put(("log", f"Update to {sha[:7]} skipped: declined at launch"))
		return
	try:
		changed: list[str] = installRevision(revisionZip(sha), sha, root)
	except (OSError, http.client.HTTPException, zipfile.BadZipFile, SyntaxError, RuntimeError) as e:
		log.put(("log", f"Update to {sha[:7]} not installed: {e}"))
		return
	log.put(("log", f"Updated to {sha[:7]}: {', '.join(changed) or 'no file changes'}. Restart Daedalus to use it."))
	if changed:
		log.put(("status", f"Daedalus updated to {sha[:7]}: restart to use it"))
