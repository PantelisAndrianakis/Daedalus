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

from tools import _desktop, _phrases, coding_tools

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
	if "cancelled" in data:
		raise coding_tools.Cancelled(data["cancelled"])
	if "error" in data:
		raise ValueError(data["error"])
	return data

def windows(host: bool) -> dict[str, str]:
	result: str = subprocess.check_output(command(host) + ["list", str(os.getpid())], text=True, encoding="utf-8", timeout=10)
	return exchange(result)["windows"]

class LinkedGrant(_desktop.Grant):
	automatic: bool = False

	def __init__(self, session: str, target: str, emergency: Callable, host: bool, revoked: threading.Event | None = None):
		self.session: str = session
		self.target: str = target
		self.host: bool = host
		self._emergency: Callable = emergency
		self.used: float = float("-inf")
		self.revoked: threading.Event = revoked if revoked is not None else threading.Event()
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
			if stop is not None:
				self.check(stop)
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

	def monitor(self, enabled: bool) -> None:
		if not self.revoked.is_set():
			self.request({"op": "monitor", "enabled": enabled, "limit": self.drift}, self.revoked)
		self.monitoring = enabled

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
		reply: dict = self.request({"op": name, "args": params, "follow": "_followWindow" in args, "tolerance": self.tolerance, "reviewed": args.get("_reviewed")}, stop)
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

class AutomaticGrant(LinkedGrant):
	"""Use one explicit Full control grant with a shared stop signal for both helpers."""
	automatic: bool = True

	def __init__(self, session: str, emergency: Callable):
		super().__init__(session, "", emergency, True)
		try:
			self.linux: LinkedGrant = LinkedGrant(session, "", lambda unused: emergency(self), False, self.revoked)
			if self.revoked.is_set():
				raise ValueError("Desktop helper stopped during startup.")
		except Exception:
			self.revoked.set()
			raise

	def proxy(self, title: str, proxies: dict) -> str:
		suffix: str = " (" + os.environ["WSL_DISTRO_NAME"] + ")"
		matches: list[str] = [key for key, label in proxies.items() if label.removeprefix("[WARN:COPY MODE] ") in (title, title + suffix)]
		if len(matches) > 1:
			raise ValueError("Multiple WSL windows have this title.")
		return next(iter(matches), "")

	def activeWindow(self) -> str:
		try:
			host: dict = self.request({"op": "inventory"})
			key: str = host["active"]
			if key in host["windows"]:
				return key
			if key in host["proxies"]:
				linux: dict = self.linux.request({"op": "inventory"})
				active: str = linux["active"]
				title: str = linux["windows"].get(active, "")
				if title and self.proxy(title, host["proxies"]) == key:
					return active
		except (ValueError, OSError, coding_tools.Cancelled):
			pass
		return ""

	def browser(self, window: str) -> bool:
		if "@" in window:
			return self.linux.browser(window)
		return super().browser(window)

	def execute(self, name: str, args: dict, stop: threading.Event) -> str:
		self.check(stop)
		if name == "switch_window" and args.get("cycle"):
			result: str = super().execute(name, args, stop)
			if "_followWindow" in args:
				key: str = self.activeWindow()
				if not key:
					raise ValueError("No verified application switch.")
				args["_followWindow"]["window"] = key
			return result
		if name not in ("list_windows", "switch_window", "open_application"):
			if "@" in args.get("window", ""):
				self.linux.tolerance = self.tolerance
				if not self.monitoring or name not in ("click", "scroll"):
					return self.linux.execute(name, args, stop)
				self.monitor(False)
				self.linux.drift = self.drift
				try:
					self.linux.monitor(True)
					return self.linux.execute(name, args, stop)
				finally:
					self.linux.monitor(False)
					if not self.revoked.is_set() and not stop.is_set():
						self.monitor(True)
			return super().execute(name, args, stop)

		field: str = "app" if name == "open_application" else "title"
		query: str = args.get(field, "").strip()
		platform: str = ""
		prefix, _, rest = query.partition(" ")
		if rest and prefix.casefold() in ("windows", "linux"):
			platform = prefix.casefold()
		if name != "list_windows" and not query:
			raise ValueError("Name an application or window.")
		if name == "open_application":
			probe: dict = {"op": "application", "app": query.casefold()}
			if platform and rest.strip().casefold() in _phrases.FOLDERS:
				query = rest.strip()
			elif not platform and (query.casefold() in _phrases.FOLDERS or query.casefold() in ("browser", "file explorer")):
				platform = "linux" if "@" in self.activeWindow() else "windows"
			elif platform:
				# Windows Terminal and similar menu entries include the platform in their name.
				backend: LinkedGrant = self.linux if platform == "linux" else self
				if rest.strip().casefold() == "browser" or not backend.request(probe, stop)["rank"]:
					query = rest.strip()
			else:
				windowsRank: int = self.request(probe, stop)["rank"]
				linuxRank: int = self.linux.request(probe, stop)["rank"]
				if windowsRank == linuxRank:
					if not windowsRank:
						raise ValueError("No installed app matched on either desktop.")
					raise ValueError("Both desktops match. Say open Windows or open Linux before the app name.")
				platform = "windows" if windowsRank > linuxRank else "linux"
			params: dict = args | {"app": query}
			if platform == "linux":
				return self.linux.execute(name, params, stop)
			return super().execute(name, params, stop)

		host: dict = self.request({"op": "inventory"}, stop)
		linux: dict = self.linux.request({"op": "inventory"}, stop)
		items: dict = host["windows"] | linux["windows"]
		if name == "list_windows":
			return json.dumps(items, ensure_ascii=False)
		if platform:
			items = linux["windows"] if platform == "linux" else host["windows"]
			if not any(title.casefold() == query.casefold() for title in items.values()):
				query = rest.strip()
		needle: str = query.casefold()
		exact: list[str] = [key for key, title in items.items() if title.casefold() == needle]
		matches: list[str] = exact or [key for key, title in items.items() if needle in title.casefold()]
		if not matches:
			raise ValueError("No open window matches that title.")
		if len(matches) != 1:
			raise ValueError("Several windows match. Specify Linux or Windows and a unique title.")

		key: str = matches[0]
		focus: dict = {"op": "focus", "window": key, "title": items[key]}
		if key in linux["windows"]:
			proxy: str = self.proxy(items[key], host["proxies"])
			if proxy and proxy != host["active"]:
				self.request({"op": "focus", "window": proxy, "title": host["proxies"][proxy]}, stop)
			self.linux.request(focus, stop)
			if proxy:
				if self.request({"op": "active"}, stop)["window"] != proxy:
					raise ValueError("WSLg focus changed. Remaining commands stopped.")
		else:
			try:
				self.request(focus, stop)
			except ValueError:
				# WSLg can immediately reclaim focus from Windows. Retry only activation, before sending input.
				if host["active"] not in host["proxies"]:
					raise
				stop.wait(0.15)
				if self.request({"op": "active"}, stop)["window"] != host["active"]:
					raise
				self.request(focus, stop)
		self.check(stop)
		if "_followWindow" in args:
			args["_followWindow"]["window"] = key
		return "Switched windows."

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
				if name == "monitor":
					if host:
						grant.drift = request["limit"]
						grant.monitor(request["enabled"])
					else:
						from tools._safety import Takeover
						if linux.input.takeover is None:
							linux.input.takeover = Takeover(linux.input)
						linux.input.takeover.arm(request["enabled"], request["limit"])
					respond({"ok": True})
					continue
				if name == "preview":
					from tools._safety import describe
					respond({"target": describe(grant if host else linux, request["args"], stop, True)})
					continue
				if name == "focus_marker":
					key: str = request["window"]
					if host:
						grant.activate({"window": key}, stop)
					else:
						linux.window(key)
						linux.activate(key)
					respond({"ok": True})
					continue
				if name == "frame":
					from tools._live import capture
					frame: bytes = capture(grant if host else linux, request["window"], stop)
					respond({"png": base64.b64encode(frame).decode("ascii")})
					continue
				if name in ("inventory", "focus", "application"):
					if target:
						raise ValueError("Automatic switching requires Full control.")
					if name == "inventory":
						items: dict = _desktop.windows() if host else linux.windows()
						proxies: dict = {}
						if host:
							import win32gui
							for key in list(items):
								if win32gui.GetClassName(int(key.split(":")[-1])) == "RAIL_WINDOW":
									proxies[key] = items.pop(key)
						respond({"windows": items, "proxies": proxies, "active": _desktop.activeWindow() if host else linux.activeWindow()})
					elif name == "focus":
						key: str = request["window"]
						if host:
							hwnd: int = grant.window({"window": key}, stop)
							if _desktop.win32gui.GetWindowText(hwnd) != request["title"]:
								raise ValueError("Window title changed. Repeat the command.")
							grant.activate({"window": key}, stop)
						else:
							if linux.window(key).property("Name") != request["title"]:
								raise ValueError("Window title changed. Repeat the command.")
							linux.activate(key)
						respond({"window": key})
					else:
						app: str = request["app"]
						if host:
							import pythoncom
							from win32com.client import Dispatch
							alias: str = {"chrome": "google chrome", "edge": "microsoft edge", "explorer": "file explorer", "note pad": "notepad"}.get(app, app)
							pythoncom.CoInitialize()
							try:
								folder = Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
								rank: int = 0
								for item in folder.Items():
									grant.check(stop)
									if item.Name.casefold() == alias and not item.IsFolder:
										rank = 2 if alias == app else 1
										break
							finally:
								pythoncom.CoUninitialize()
						else:
							rank, _ = linux.applications(app)
						respond({"rank": rank})
					continue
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
				pointer = grant if host else linux.input
				pointer.tolerance = 4 if request.get("tolerance") == 4 else 0
				if host:
					services: dict = {"desktop": grant, "capture": lambda png: reply.update(png=base64.b64encode(png).decode("ascii"))}
					services["reviewedClick"] = request.get("reviewed")
					services["approvedDisplay"] = name == "screenshot" and args.get("entire", False)
					if request["follow"]:
						services["followWindow"] = reply["follow"]
					# The parent has already checked the session, plugins and user approval.
					reply["result"] = coding_tools.execute({"name": name, "arguments": json.dumps(args)}, lambda *unused: True, stop, {}, "bridge", services)
				else:
					if request.get("reviewed"):
						args["_reviewed"] = request["reviewed"]
					reply["result"] = linux.execute(name, args, reply, request["follow"])
				respond(reply)
			except coding_tools.Cancelled as error:
				respond({"cancelled": str(error)})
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
