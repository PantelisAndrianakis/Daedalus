import os
import re
import secrets
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .coding_tools import WINDOWS

class _Job:
	def __init__(self, process: subprocess.Popen):
		self.process: subprocess.Popen = process
		self.tail: bytearray = bytearray()
		# Total bytes ever received, so a watcher can tell which tail bytes are new and whether any scrolled out unseen.
		self.received: int = 0
		self.truncated: bool = False
		self.done: bool = False
		self.game: bool = False

	def collect(self) -> None:
		with self.process.stdout as stream:
			while True:
				chunk: bytes = stream.read1(8192)
				if not chunk:
					break

				with _lock:
					self.received += len(chunk)
					self.tail.extend(chunk)
					if len(self.tail) > 6000:
						del self.tail[:-6000]
						self.truncated = True

		self.process.wait()
		with _lock:
			self.done = True

	def terminate(self) -> None:
		if self.done:
			return

		if WINDOWS:
			if self.process.poll() is None:
				executable: Path = Path(os.environ["SystemRoot"], "System32", "taskkill.exe")
				subprocess.run([str(executable), "/T", "/F", "/PID", str(self.process.pid)], capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
		else:
			try:
				os.killpg(self.process.pid, signal.SIGKILL)
			except ProcessLookupError:
				pass

		self.process.wait(timeout=5)

_lock: threading.Lock = threading.Lock()
_jobs: dict[tuple[str, str], _Job] = {}
_closed: bool = False

def start(session: str, path: Path, command: str | list[str]) -> str:
	if not command or isinstance(command, str) and not command.strip():
		raise ValueError("A command is required.")

	game: bool = isinstance(command, list)
	arguments: list[str] = command if game else ["/bin/sh", "-c", command]
	if WINDOWS and not game:
		executable: Path = Path(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
		arguments = [str(executable), "-NoProfile", "-NonInteractive", "-Command", command]

	with _lock:
		if _closed:
			raise ValueError("The application is closing.")

		if len(_jobs) >= 8:
			for key, job in _jobs.items():
				if job.done:
					del _jobs[key]
					break
			else:
				raise ValueError("Eight background tasks are running. Stop a task first.")

		taskId: str = secrets.token_hex(8)
		process: subprocess.Popen = subprocess.Popen(arguments, cwd=path, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=not WINDOWS, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
		task: _Job = _Job(process)
		task.game = game
		_jobs[session, taskId] = task
		threading.Thread(target=task.collect, daemon=True).start()
		if game:
			return f"Started game {taskId} PID {process.pid}. Check game_logs and the game window before reporting success."
		return "Started task " + taskId

def inspectTask(session: str, taskId: str | None, terminate: bool) -> str:
	with _lock:
		if taskId is None and not terminate:
			lines: list[str] = []
			for (owner, identifier), job in _jobs.items():
				if owner == session:
					lines.append(identifier + (f" Exit {job.process.returncode}" if job.done else " Running"))
			return "\n".join(lines) or "No tasks."

		task: _Job | None = _jobs.get((session, taskId))
		if task is None:
			raise ValueError("Unknown task ID.")

		if terminate and not task.done:
			task.terminate()

		status: str = f"Exit {task.process.returncode}" if task.done or terminate or task.game and task.process.poll() is not None else "Running"
		return status + "\n" + ("[last 6000 bytes]\n" if task.truncated else "") + task.tail.decode("utf-8", "replace")

def watchTask(session: str, taskId: str, pattern: "re.Pattern[str] | None", seconds: int, fromStart: bool, stop: threading.Event, gate: "Callable[[], None] | None") -> str:
	"""Block until a task prints a line matching pattern, exits or seconds pass. Only output after the call counts unless fromStart."""
	from .coding_tools import Cancelled

	with _lock:
		task: _Job | None = _jobs.get((session, taskId))
		if task is None:
			raise ValueError("Unknown task ID.")
		scanned: int = task.received - len(task.tail) if fromStart else task.received

	pending: bytes = b""
	missed: bool = False
	deadline: float = time.monotonic() + seconds
	while True:
		with _lock:
			received: int = task.received
			window: bytes = bytes(task.tail)
			done: bool = task.done
		first: int = received - len(window)
		if scanned < first:
			# More than the 6000 byte tail arrived between two checks; the skipped part was never scanned.
			missed = True
			scanned = first
			pending = b""
		lines: list[bytes] = (pending + window[scanned - first:]).split(b"\n")
		scanned = received
		pending = lines.pop()
		if done and pending:
			lines.append(pending)
			pending = b""

		if pattern is not None:
			for line in lines:
				text: str = line.decode("utf-8", "replace").rstrip("\r")
				# A line cap keeps a pathological pattern from stalling on one enormous line.
				if pattern.search(text[:4000]):
					status: str = f"exited with code {task.process.returncode}" if done else "still running"
					return _watchReport(f"Matched: {text[:500]}\nTask {status}.", window, missed)

		if done:
			return _watchReport(f"Task exited with code {task.process.returncode}" + (" without a match." if pattern is not None else "."), window, missed)
		if time.monotonic() >= deadline:
			return _watchReport(f"Task still running after {seconds} seconds" + (" without a match" if pattern is not None else "") + ". Call monitor_task again to keep waiting.", window, missed)
		if gate is not None:
			gate()
		if stop.wait(0.25):
			raise Cancelled("Stopped.")

def _watchReport(headline: str, window: bytes, missed: bool) -> str:
	notice: str = "\n[Output arrived faster than it could be scanned; some lines were skipped.]" if missed else ""
	return headline + notice + "\nLast output:\n" + window[-1500:].decode("utf-8", "replace")

def gameTask(session: str, taskId: str, close: bool, force: bool = False) -> str:
	with _lock:
		task = _jobs.get((session, taskId))
		if not task or not task.game:
			raise ValueError("Expected a game launched by this chat.")
		process = task.process
		if close and process.poll() is None:
			if force:
				task.terminate()
			elif WINDOWS:
				import win32gui
				import win32process

				def requestClose(hwnd: int, unused: object) -> bool:
					if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] == process.pid and process.poll() is None:
						win32gui.PostMessage(hwnd, 0x0010, 0, 0)
					return True

				win32gui.EnumWindows(requestClose, None)
			else:
				process.terminate()
	if close:
		try:
			process.wait(timeout=4)
		except subprocess.TimeoutExpired:
			raise ValueError("Game still running. Check for a save prompt before requesting forced termination.")
	return inspectTask(session, taskId, False)

def shutdown() -> None:
	global _closed
	with _lock:
		_closed = True
		for task in _jobs.values():
			try:
				task.terminate()
			except (OSError, subprocess.TimeoutExpired):
				if task.process.poll() is None:
					task.process.kill()
