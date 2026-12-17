"""Keep live provider requests separate from the local approval and execution path."""
import json
import os
import queue
import threading
import time
from typing import Any

from tools import _desktop, _safety, coding_tools

TOOL: dict = {"name": "desktop", "description": "Request one local command such as click Save, type Hello, scroll down, press Enter or open Notepad. Never retry failed requests.", "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}

class Actions:
	def __init__(self, grant: Any):
		self.grant = grant
		self.session: str = grant.session
		self.pending: queue.Queue = queue.Queue()
		self.results: queue.Queue = queue.Queue()
		self.seen: set[str] = set()
		self.cancel: threading.Event = threading.Event()
		self.worker: threading.Thread | None = None

	def request(self, identifier: str, command: str) -> None:
		if not isinstance(identifier, str) or not identifier or identifier in self.seen:
			return
		self.seen.add(identifier)
		if not isinstance(command, str) or not command.isprintable() or not 1 <= len(command) <= 300 or (self.worker and self.worker.is_alive()):
			self.results.put((identifier, "Rejected. Do not retry."))
			return
		self.cancel = threading.Event()
		self.worker = threading.Thread(target=self.execute, args=(identifier, command, self.cancel), daemon=True)
		self.worker.start()

	def execute(self, identifier: str, command: str, stop: threading.Event) -> None:
		grant = self.grant
		report: str = "Not confirmed. Stop and ask the user. Do not retry."
		armed: bool = False
		try:
			if grant.revoked.is_set() or self.session != grant.session or stop.is_set():
				return
			window: str = grant.target or (_desktop.activeWindow() if os.name == "nt" else grant.activeWindow())
			steps: list[dict] = _desktop.localCommands(command, window)
			if len(steps) != 1:
				return
			step: dict = steps[0]
			name: str = step["name"]
			args: dict = json.loads(step["arguments"])
			if name in _desktop.FULL_COMMANDS:
				if grant.target:
					return
			elif not window or name not in ("press_key", "scroll", "type_text", "click", "point_to", "browser_action"):
				return
			if name == "click" and not (args.get("button") or args.get("name")):
				return
			if name == "press_key" and any(part in args["key"].lower().split("+") for part in ("alt", "meta")):
				return

			def approve(tool: str, detail: str, action: dict) -> bool:
				nonlocal armed
				if armed or tool != name or stop.is_set() or grant.session != self.session or grant.revoked.is_set():
					return False
				if tool == "click":
					review: dict = _safety.preview(grant, action, stop)
					detail = f"{review['title']} · {review['label']} ({review['x']}, {review['y']})\n" + detail
				answer: queue.Queue = queue.Queue()
				expiry: float = time.monotonic() + 24
				self.pending.put((stop, expiry, f"{command}\nWindow {window or 'Full control'}\n{detail}", answer))
				while not stop.is_set() and not grant.revoked.is_set() and grant.session == self.session:
					try:
						allowed: bool = answer.get(timeout=0.1)
					except queue.Empty:
						if time.monotonic() >= expiry:
							return False
						continue
					if not allowed or time.monotonic() >= expiry or stop.is_set() or grant.revoked.is_set() or grant.session != self.session:
						return False
					grant.monitor(True)
					armed = True
					return True
				return False

			coding_tools.execute(step, approve, stop, {}, self.session, {"desktop": grant, "desktopApproval": approve})
			report = "Action sent once. Confirm the result with the user."
		except Exception:
			# Tool errors and window titles can contain private text.
			report = "Not confirmed. Do not retry."
		finally:
			if armed and not grant.revoked.is_set():
				try:
					grant.monitor(False)
				except Exception:
					grant.revoked.set()
			if not stop.is_set():
				self.results.put((identifier, report))
