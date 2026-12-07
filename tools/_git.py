import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from .coding_tools import Cancelled, WINDOWS
from ._vcs import repository

def inspectRepository(path: Path, options: list[str], stop: threading.Event) -> str:
	executable: str | None = shutil.which("git")
	if not executable:
		raise ValueError("Git is not installed.")

	command: list[str] = [executable, "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull, "-c", "color.ui=false"] + options
	environment: dict[str, str] = os.environ.copy()
	if options[0] in ("init", "--literal-pathspecs"):
		for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE"):
			if key in environment:
				raise ValueError(f"Unset {key} before changing a local repository.")
	environment["GIT_TERMINAL_PROMPT"] = "0"
	environment["GIT_NO_LAZY_FETCH"] = "1"
	with subprocess.Popen(command, cwd=path, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0) as process:
		output: bytearray = bytearray()

		def readOutput() -> None:
			output.extend(process.stdout.read(12001))

		reader: threading.Thread = threading.Thread(target=readOutput, daemon=True)
		reader.start()
		deadline: float = time.monotonic() + 30
		while process.poll() is None:
			if stop.wait(0.05) or len(output) > 12000 or time.monotonic() >= deadline:
				process.kill()
				process.wait()
				break

		reader.join()
		if stop.is_set():
			raise Cancelled("Git stopped.")

		result: str = output[:12000].decode("utf-8", "replace")
		if process.returncode and options[0] in ("init", "--literal-pathspecs"):
			raise ValueError(result.strip() or "Git failed or timed out.")
		if len(output) > 12000:
			return result + "\n[output truncated]"

		if process.returncode:
			raise ValueError(result.strip() or "Git timed out.")
		return result or "No changes."

def revision(path: Path, value: str, stop: threading.Event) -> str:
	if not value.strip() or value.startswith("-") or any(ord(char) < 32 for char in value):
		raise ValueError("Specify a Git commit, tag or branch.")
	commit: str = inspectRepository(path, ["--literal-pathspecs", "rev-parse", "--verify", "--end-of-options", value + "^{commit}"], stop).strip()
	if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit):
		raise ValueError("Could not resolve a single commit.")
	return commit

def selectedFiles(path: Path, value: str) -> list[str]:
	files: list[str] = []
	for line in value.splitlines():
		item: Path = Path(line)
		if not item.parts or item.anchor or ".." in item.parts or ":" in line or any(part.lower() == ".git" for part in item.parts):
			raise ValueError("Provide an exact relative file path.")
		target: Path = path / item
		if target.resolve() != target or target.is_symlink() or target.exists() and not target.is_file():
			raise ValueError("Choose individual regular files, not links or folders.")
		files.append(item.as_posix())
	if not files:
		raise ValueError("Select at least one file.")
	return files

def checkpoint(path: Path, stop: threading.Event) -> str:
	head: str = revision(path, "HEAD", stop)
	commit: str = inspectRepository(path, ["--literal-pathspecs", "stash", "create", "Daedalus checkpoint"], stop).strip().splitlines()[-1]
	if commit == "No changes.":
		commit = head
	if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit):
		raise ValueError("Git could not capture a checkpoint: " + commit)
	ref: str = f"refs/daedalus/checkpoints/{time.time_ns()}-{uuid4().hex[:8]}"
	inspectRepository(path, ["--literal-pathspecs", "update-ref", ref, commit, ""], stop)
	return "Tracked files checkpoint: " + ref

def beforeEdit(paths: list[Path], approve: Callable, stop: threading.Event) -> str:
	roots: set[Path] = set()
	for file in paths:
		kind, root = repository(file.parent)
		if kind == "git":
			roots.add(root)
	results: list[str] = []
	for root in sorted(roots):
		if not shutil.which("git"):
			results.append("Git unavailable. Using local edit snapshot only.")
			continue
		if not approve("git_checkpoint", f"{root}\n\nSave tracked changes in a local Git checkpoint before editing. Excludes untracked files."):
			raise Cancelled("Checkpoint declined. Edit cancelled.")
		refs: str = inspectRepository(root, ["--literal-pathspecs", "rev-parse", "--revs-only", "HEAD"], stop)
		if refs == "No changes.":
			results.append("No initial commit. Using local edit snapshot only.")
			continue
		results.append(checkpoint(root, stop))
	return "".join("\n" + result for result in results)
