"""Run one request through the local model without the window: python headless.py "request". Progress goes to stderr and the answer to stdout, so the answer can be piped or captured by a script."""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from chat.generation import projectInstructions, streamChat
from core import server
from core.config import NO_WINDOW, loadSettings
from tools import coding_tools

def main() -> int:
	parser: argparse.ArgumentParser = argparse.ArgumentParser(description="Run one request through the local Daedalus model without the window. Uses the model the open Daedalus window is running, or starts the one chosen in Settings and stops it afterwards.")
	parser.add_argument("request", nargs="?", default="-", help="the request; leave out or give - to read it from standard input")
	parser.add_argument("--folder", default=os.getcwd(), help="working folder for files and commands (default: the current folder)")
	parser.add_argument("--allow-changes", action="store_true", help="let tools change files and run commands without asking; without it only reading tools run")
	parser.add_argument("--json", action="store_true", help="print each step as one JSON object per line instead of plain text")
	options: argparse.Namespace = parser.parse_args()
	request: str = (sys.stdin.read() if options.request == "-" else options.request).strip()
	folder: Path = Path(options.folder).resolve()
	if not request:
		parser.error("the request is empty")
	if not folder.is_dir():
		parser.error(f"not a folder: {folder}")

	def report(kind: str, text: str) -> None:
		# The answer alone goes to stdout in plain mode.
		if options.json:
			print(json.dumps({"type": kind, "text": text}, ensure_ascii=False), flush=True)
		elif kind == "answer":
			print(text, flush=True)
		elif kind != "changes":
			print(f"[{kind}] {text}", file=sys.stderr, flush=True)

	settings: dict = loadSettings()
	server.setPort(settings["port"])
	process: subprocess.Popen | None = None
	stop: threading.Event = threading.Event()
	try:
		if not server.serverReady():
			# No window is serving the model: load it for this run only, on a free port.
			port: int = server.freePort(settings["port"])
			server.setPort(port)
			try:
				arguments: list[str] = server.serverArgs({**settings, "port": port})
			except (OSError, KeyError, ValueError, IndexError) as error:
				report("error", f"The model server cannot start ({error}). Open Daedalus once and start the model in Settings.")
				return 1
			report("status", "Loading " + settings["model_file"])
			process = subprocess.Popen(arguments, cwd=os.path.dirname(arguments[0]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
			while process.poll() is None and not server.serverReady():
				time.sleep(1)
			if process.poll() is not None:
				report("error", "The model server stopped while loading. Start the model in Daedalus Settings to see why.")
				return 1
		capabilities: dict = {}
		context: int = server.serverContext(capabilities)
		answer: list[str] = []
		declined: list[str] = []

		def delta(kind: str, text: str) -> None:
			if kind == "content":
				answer.append(text)
			elif kind == "activity":
				report("activity", text)

		def approve(name: str, detail: str) -> bool:
			if options.allow_changes or name in coding_tools.PLAN_TOOLS:
				return True
			declined.append(name)
			report("declined", name + ": pass --allow-changes to let tools change files and run commands")
			return False

		system: str = settings["system_prompt"] + "\nUse this project working folder for files and commands unless the user specifies another path: " + json.dumps(str(folder)) + projectInstructions(folder) + "\nNobody is watching this run: do not ask questions, decide and say what you assumed."
		streamChat([{"role": "system", "content": system.strip()}, {"role": "user", "content": request}], stop, delta, approve, context, f"headless-{os.getpid()}", None, None, {"sandbox": bool(settings.get("sandbox_shell")), "tool_caps": capabilities, "workspace": str(folder), "changes": lambda text: report("changes", text)})
		report("answer", "".join(answer).strip())
		# A run cut short by a declined tool did not do what was asked.
		return 3 if declined else 0
	except KeyboardInterrupt:
		stop.set()
		report("error", "Stopped.")
		return 130
	except OSError as error:
		report("error", f"The run failed: {error}")
		return 1
	finally:
		if process is not None:
			process.terminate()

if __name__ == "__main__":
	raise SystemExit(main())
