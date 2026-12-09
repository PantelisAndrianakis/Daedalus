"""Record operational events without storing user content or exception messages."""
import ctypes
import os
import re
import sys
import threading
from contextlib import contextmanager
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import TracebackType

CHANNELS: tuple[str, ...] = ("daedalus", "server", "tools", "desktop", "errors")
_folder: Path | None = None
_day: date | None = None
_lock: threading.RLock = threading.RLock()
warning: str = ""

@contextmanager
def _synchronized() -> Iterator[bool]:
	global warning
	with _lock:
		if os.name != "nt":
			yield True
			return

		# Windows append streams can overwrite each other when two test instances share the logs.
		kernel = ctypes.windll.kernel32
		kernel.CreateMutexW.restype = ctypes.c_void_p
		handle: ctypes.c_void_p = ctypes.c_void_p(kernel.CreateMutexW(None, False, r"Local\DaedalusLogWriter"))
		if not handle.value:
			warning = "Cannot open the log writer lock."
			yield False
			return

		try:
			if kernel.WaitForSingleObject(handle, 2000) not in (0, 128):
				warning = "Timed out waiting for the log writer."
				yield False
				return
			try:
				yield True
			finally:
				kernel.ReleaseMutex(handle)
		finally:
			kernel.CloseHandle(handle)

def maintain() -> None:
	global _day, warning
	with _synchronized() as acquired:
		if not acquired:
			return
		today: date = datetime.now(timezone.utc).date()
		if _folder is None or (_day == today and not warning):
			return

		try:
			_folder.mkdir(mode=0o700, exist_ok=True)
			if _folder.resolve() != _folder:
				raise OSError("Linked log directory.")

			for channel in CHANNELS:
				path: Path = _folder / (channel + ".log")
				if path.is_symlink():
					raise OSError("Linked log file.")
				if path.exists():
					stat: os.stat_result = path.stat()
					if not path.is_file() or stat.st_nlink != 1:
						raise OSError("Invalid log file.")
					written: date = datetime.fromtimestamp(stat.st_mtime, timezone.utc).date()
					if stat.st_size and written < today:
						archive: Path = path.with_suffix(".log." + written.isoformat())
						if archive.exists() or archive.is_symlink():
							archive = archive.with_name(archive.name + "." + os.urandom(6).hex())
						path.rename(archive)

				if not path.exists():
					path.touch(mode=0o600)

			cutoff: str = (today - timedelta(days=6)).isoformat()
			for archive in _folder.iterdir():
				match: re.Match | None = re.fullmatch(r"([a-z]+)\.log\.(\d{4}-\d\d-\d\d)(?:\.[a-f0-9]{12})?", archive.name)
				if match and match[1] in CHANNELS and match[2] < cutoff and archive.is_file() and not archive.is_symlink():
					archive.unlink()

			_day = today
			warning = ""
		except (OSError, RuntimeError, ValueError, OverflowError):
			warning = "Disk logging unavailable. Check the logs folder and permissions."

def record(channel: str, event: str, error: BaseException | None = None) -> None:
	global warning
	if _folder is None or channel not in CHANNELS:
		return

	with _synchronized() as acquired:
		if not acquired:
			return
		if not warning:
			maintain()
		if warning:
			return

		# Callers supply fixed event labels, registered tool names and numeric diagnostics only.
		# A wrapper raised "from" another error only names the re-raise line, so the chain is followed to where the failure began.
		link: BaseException | None = error
		depth: int = 0
		while link is not None and depth < 4:
			event += (" from " if depth else " ") + (type(link).__name__ if type(link).__module__ == "builtins" else "ExternalError")
			# The raising source file and line trace a failure without storing the message, which can hold user content.
			trace: TracebackType | None = link.__traceback__
			while trace is not None and trace.tb_next is not None:
				trace = trace.tb_next
			if trace is not None:
				event += f" at {Path(trace.tb_frame.f_code.co_filename).name}:{trace.tb_lineno:d}"
			link = link.__cause__ or (None if link.__suppress_context__ else link.__context__)
			depth += 1
		now: str = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
		try:
			path: Path = _folder / (channel + ".log")
			if path.resolve() != path or path.stat().st_nlink != 1:
				raise OSError("Unsafe log file.")
			with path.open("a", encoding="utf-8") as output:
				output.write(f"{now} {event}\n")
		except (OSError, RuntimeError):
			warning = "Cannot write logs. Check free space and permissions."

def failure(channel: str, event: str, error: BaseException | None = None) -> None:
	record(channel, event, error)
	record("errors", channel + " " + event, error)

def start(folder: Path) -> None:
	global _folder, _day
	_folder = folder.absolute()
	_day = None
	record("daedalus", "Application starting")

	def uncaught(kind: type, error: BaseException, trace: TracebackType | None) -> None:
		record("errors", "Unhandled application exception", error)
		sys.__excepthook__(kind, error, trace)

	def worker(args: threading.ExceptHookArgs) -> None:
		record("errors", "Unhandled worker exception", args.exc_value)
		threading.__excepthook__(args)

	sys.excepthook = uncaught
	threading.excepthook = worker

def serverLine(line: str) -> None:
	if re.search(r"\b(error|fatal|failed|failure|exception)\b", line, re.I):
		failure("server", "Server reported an error")
	elif re.search(r"\b(warn|warning)\b", line, re.I):
		record("server", "Server warning")
	elif "tokens per second" in line:
		speed: re.Match | None = re.search(r"(\d{1,5}\.\d{1,4}) tokens per second", line)
		if speed:
			record("server", "Throughput tokens/s=" + speed[1])
