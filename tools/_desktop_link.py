"""Keep the Linux system Python and the WSL Windows helper on a private pipe for one grant."""
import base64
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import _desktop, coding_tools

def command(host: bool) -> list[str]:
	script: str = str(Path(__file__).resolve())
	if not host:
		return ["/usr/bin/python3", "-I", "-B", script]
	python: str | None = shutil.which("python.exe")
	if not python or not shutil.which("wslpath"):
		raise ValueError("Windows control requires WSL interoperability and Windows Python on PATH.")
	script = subprocess.check_output(["wslpath", "-w", script], text=True, timeout=3).strip()
	return [python, "-I", "-B", script]

def exchange(line: str) -> dict:
	if not line:
		raise ValueError("Desktop helper stopped. Check the desktop dependencies and session.")
	data: dict = json.loads(line)
	if "error" in data:
		raise ValueError(data["error"])
	return data

def windows(host: bool) -> dict[str, str]:
	result: str = subprocess.check_output(command(host) + ["list", str(os.getpid())], text=True, encoding="utf-8", timeout=10)
	return exchange(result)["windows"]

class LinkedGrant(_desktop.Grant):
	def __init__(self, session: str, target: str, emergency: Callable, host: bool):
		self.session: str = session
		self.target: str = target
		self.host: bool = host
		self._emergency: Callable = emergency
		self.used: float = float("-inf")
		self.revoked: threading.Event = threading.Event()
		self._lock: threading.Lock = threading.Lock()
		self._replies: queue.Queue = queue.Queue()
		self._process: subprocess.Popen = subprocess.Popen(command(host) + ["serve", str(os.getpid()), target or "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
		self.thread: threading.Thread = threading.Thread(target=self._watch, daemon=True)
		self.thread.start()
		try:
			try:
				response: dict = exchange(self._replies.get(timeout=8))
			except queue.Empty:
				raise ValueError("Desktop helper did not start within eight seconds.") from None
			if not response.get("ready"):
				raise ValueError("Desktop helper failed to start.")
		except Exception:
			self.revoked.set()
			raise

	def _watch(self) -> None:
		def receive() -> None:
			try:
				for line in self._process.stdout:
					self._replies.put(line)
			finally:
				self._replies.put("")
				if not self.revoked.is_set():
					self.revoked.set()
					self._emergency(self)

		threading.Thread(target=receive, daemon=True).start()
		self.revoked.wait()
		try:
			self._process.stdin.close()
		except OSError:
			pass
		try:
			self._process.wait(timeout=2)
		except subprocess.TimeoutExpired:
			self._process.terminate()

	def request(self, data: dict, stop: threading.Event | None = None) -> dict:
		if not self._lock.acquire(timeout=0.05 if stop is None else 3):
			raise ValueError("Desktop is busy.")
		try:
			if self.revoked.is_set():
				raise ValueError("Desktop Control stopped.")
			self._process.stdin.write(json.dumps(data) + "\n")
			deadline: float = time.monotonic() + (2 if stop is None else 120)
			while True:
				if self.revoked.is_set():
					raise coding_tools.Cancelled("Desktop Control stopped.")
				if stop is not None and stop.is_set():
					self.revoked.set()
					self._emergency(self)
					raise coding_tools.Cancelled("Desktop Control stopped.")
				if time.monotonic() >= deadline:
					self.revoked.set()
					self._emergency(self)
					raise ValueError("Desktop helper timed out. Access revoked.")
				try:
					return exchange(self._replies.get(timeout=0.04))
				except queue.Empty:
					continue
		finally:
			self._lock.release()

	def activeWindow(self) -> str:
		try:
			return self.request({"op": "active"})["window"]
		except (ValueError, OSError, coding_tools.Cancelled):
			return ""

	def browser(self, window: str) -> bool:
		try:
			return self.request({"op": "browser", "window": window})["browser"]
		except (OSError, coding_tools.Cancelled) as error:
			raise ValueError("Desktop Control stopped.") from error

	def execute(self, name: str, args: dict, stop: threading.Event) -> str:
		self.check(stop)
		params: dict = {key: value for key, value in args.items() if not key.startswith("_")}
		question: str = params.pop("question", "") if name == "screenshot" else ""
		reply: dict = self.request({"op": name, "args": params, "follow": "_followWindow" in args}, stop)
		self.check(stop)
		if "_followWindow" in args:
			args["_followWindow"].update(reply["follow"])
		result: str = reply["result"]
		if "png" in reply:
			if not args.get("_capture"):
				raise ValueError("Screenshots need an active chat.")
			args["_capture"](base64.b64decode(reply["png"], validate=True))
			if question and args.get("_vision"):
				self.check(stop)
				result += "\n" + args["_vision"](question, reply["png"])
		return result

def respond(data: dict) -> None:
	print(json.dumps(data), flush=True)

def serve() -> None:
	mode, owner = sys.argv[1:3]
	host: bool = os.name == "nt"
	if not host:
		from tools._linux import Desktop
		linux = Desktop(int(owner))
	if mode == "list":
		respond({"windows": _desktop.windows() if host else linux.windows()})
		return

	target: str = sys.argv[3] if sys.argv[3] != "-" else ""
	stop: threading.Event = threading.Event()
	if host:
		grant = _desktop.Grant("bridge", target, lambda revoked: stop.set())
	else:
		linux.enable(target, stop)

	requests: queue.Queue = queue.Queue()
	def read() -> None:
		try:
			for line in open(sys.stdin.fileno(), "rb", buffering=0, closefd=False):
				requests.put(line)
		finally:
			stop.set()

	threading.Thread(target=read, daemon=True).start()
	respond({"ready": True})
	try:
		while not stop.is_set():
			try:
				request: dict = json.loads(requests.get(timeout=0.05))
			except queue.Empty:
				if not host:
					linux.input.poll()
				continue

			try:
				name: str = request["op"]
				if name == "active":
					respond({"window": _desktop.activeWindow() if host else linux.activeWindow()})
					continue
				if name == "browser":
					key: str = request["window"]
					if host:
						hwnd: int = int(key.split(":")[-1])
						if _desktop.identity(hwnd) != key:
							raise ValueError("The active window changed.")
						respond({"browser": _desktop.browserWindow(hwnd)})
					else:
						respond({"browser": linux.browser(key)})
					continue

				if name not in coding_tools.WINDOW_TOOLS:
					raise ValueError("Unknown desktop command.")
				args: dict = request["args"]
				reply: dict = {"follow": {}}
				if host:
					services: dict = {"desktop": grant, "capture": lambda png: reply.update(png=base64.b64encode(png).decode("ascii"))}
					if request["follow"]:
						services["followWindow"] = reply["follow"]
					# The parent has already checked the session, plugins and user approval.
					reply["result"] = coding_tools.execute({"name": name, "arguments": json.dumps(args)}, lambda *unused: True, stop, {}, "bridge", services)
				else:
					reply["result"] = linux.execute(name, args, reply, request["follow"])
				respond(reply)
			except Exception as error:
				respond({"error": str(error)})
	finally:
		if host:
			grant.revoked.set()
		else:
			linux.close()

if __name__ == "__main__":
	try:
		serve()
	except Exception as error:
		respond({"error": str(error)})
