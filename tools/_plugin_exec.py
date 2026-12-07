"""Run approved plugin commands outside the Daedalus process."""

import json
import os
from pathlib import Path
import re
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

def _run(command: list[str], payload: dict, root: Path, stop: threading.Event, timeout: float) -> str:
	if stop.is_set():
		return "Blocked: Cancelled."

	environment: dict = dict(os.environ, CLAUDE_PLUGIN_ROOT=root.as_posix(), PYTHONDONTWRITEBYTECODE="1")
	windows: bool = os.name == "nt"
	with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
		source.write(json.dumps(payload, ensure_ascii=False).encode())
		source.seek(0)
		with subprocess.Popen(command, cwd=payload.get("cwd") or Path.cwd(), env=environment, stdin=source, stdout=output, stderr=errors, creationflags=subprocess.CREATE_NO_WINDOW if windows else 0, start_new_session=not windows) as process:
			deadline: float = time.monotonic() + timeout
			while process.poll() is None:
				if stop.wait(0.05) or time.monotonic() >= deadline:
					try:
						if windows:
							subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"), "/T", "/F", "/PID", str(process.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=5)
						else:
							os.killpg(process.pid, signal.SIGKILL)
					finally:
						process.kill()

					return "Blocked: Cancelled." if stop.is_set() else "Blocked: Plugin timed out."

		output.seek(0)
		result: str = output.read(65536).decode("utf-8", "replace").strip()
		if process.returncode:
			errors.seek(0)
			return "Blocked: " + (errors.read(65536).decode("utf-8", "replace").strip() or result or f"Plugin exited with code {process.returncode}.")

		return result

def execute(root: Path, component: str, arguments: dict, stop: threading.Event) -> str:
	root = root.resolve()
	kind, _, name = component.partition(":")
	if kind == "tool" and re.fullmatch(r"[\w-]+", name):
		script: Path = root / "tools" / (name + ".py")
		return _run([sys.executable, "-I", "-B", "-X", "utf8", __file__, str(script)], arguments, root, stop, 60)

	from ._plugins import EVENTS

	if kind != "hook" or (name != "Review" and name not in EVENTS):
		raise ValueError("Unsupported plugin component.")

	bash: str = "bash"
	if os.name == "nt":
		git: Path = Path(shutil.which("git.exe") or "C:/Program Files/Git/cmd/git.exe")
		# git.exe sits in Git/cmd, or in Git/mingw64/bin when a Git Bash PATH comes first, so walk up to Git/bin/bash.exe.
		bash = next((str(folder / "bin/bash.exe") for folder in git.parents if (folder / "bin/bash.exe").is_file()), str(git.parent.parent / "bin/bash.exe"))

	payload: dict = dict(arguments, hook_event_name=name)
	payload.setdefault("cwd", str(Path.cwd()))
	if name == "Review":
		paths: list = arguments["paths"]
		if not isinstance(paths, list) or not paths:
			raise ValueError("Review needs file paths.")

		command: list[str] = [bash, (root / "hooks/bofad-check.sh").as_posix()]
		for path in paths:
			if not Path(path).is_absolute():
				raise ValueError("Review needs absolute file paths.")

			command.append(Path(path).as_posix())

		return _run(command, payload, root, stop, 60) or "No mechanical findings."

	if name == "SessionStart":
		payload.setdefault("source", "startup")

	target: str = payload.get("source" if name == "SessionStart" else "tool_name", "")
	config: dict = json.loads((root / "hooks/hooks.json").read_text(encoding="utf-8-sig"))
	results: list[str] = []
	with tempfile.TemporaryDirectory() as folder:
		if name == "Stop":
			transcript: Path = Path(folder) / "reply.jsonl"
			message: dict = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": payload.pop("reply")}]}}
			transcript.write_text(json.dumps(message, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
			payload["transcript_path"] = transcript.as_posix()
			payload.setdefault("stop_hook_active", False)

		for group in config["hooks"].get(name, []):
			matcher: str = group.get("matcher", "")
			if matcher not in ("", "*") and not re.search(matcher, target):
				continue

			for hook in group["hooks"]:
				if hook["type"] != "command" or hook.get("shell", "bash") != "bash":
					raise ValueError("Only Bash command hooks are supported.")

				result: str = _run([bash, "-c", hook["command"]], payload, root, stop, min(60, float(hook.get("timeout", 10))))
				if result.startswith("Blocked:"):
					return result

				try:
					record = json.loads(result)
				except ValueError:
					record = None
				if isinstance(record, dict):
					specific = record.get("hookSpecificOutput") or {}
					if not isinstance(specific, dict):
						raise ValueError("Invalid plugin hook output.")
					if record.get("continue") is False or record.get("decision") in ("block", "deny", "ask") or specific.get("permissionDecision") in ("deny", "ask") or "updatedInput" in specific:
						reason = specific.get("permissionDecisionReason") or record.get("reason") or record.get("stopReason") or "Hook requires review."
						return "Blocked: " + str(reason)
					result = specific.get("additionalContext") or record.get("additionalContext") or record.get("systemMessage") or ""
				if result:
					results.append(str(result))

	return "\n".join(results)

if __name__ == "__main__":
	args: dict = json.load(sys.stdin)
	sys.path.insert(0, str(Path(sys.argv[1]).parent))
	namespace: dict = runpy.run_path(sys.argv[1])
	print(namespace["run"](Path(args["path"]) if args.get("path") else None, args, threading.Event(), {}))
