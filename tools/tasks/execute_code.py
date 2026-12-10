import json
import math
import re
import sys
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from types import FrameType

from ..coding_tools import Cancelled

NAME: str = "execute_code"
DESCRIPTION: str = "Run a short Python script that calls Daedalus tools itself, so a chain of many tool calls costs one turn and only what the script prints comes back. Use for loops and pipelines: read many files and print a summary, search then filter, repeat one tool over a list. In the script, tool(name, **arguments) runs a tool with the arguments of a direct call and returns its text, or raises ValueError with the tool's error. print() what you need; json, re and math are ready. The user reviews the code first and each tool it calls keeps its own approval rule."
PARAMETERS: dict = {
	"code": ("string", "Python source, for example: for name in ('a.py', 'b.py'): print(name, len(tool('read_file', path='C:/project/' + name)))"),
}
# What comes back to the model, and how long a script may run.
LIMIT: int = 20000
SECONDS: int = 600
_SOURCE: str = "<script>"

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	call = args["_tool"]
	output: list[str] = []
	deadline: float = time.monotonic() + SECONDS

	def show(*values: object, sep: str = " ", end: str = "\n", **ignored: object) -> None:
		output.append(sep.join(str(value) for value in values) + end)

	def tool(name: str, **arguments: object) -> str:
		if stop.is_set():
			raise Cancelled("Stopped.")
		if name == NAME:
			raise ValueError("A script cannot run another script.")
		return call(name, arguments)

	def watch(frame: FrameType, event: str, argument: object) -> Callable | None:
		# Runs on every line of the script itself, so a loop that calls no tool still stops. Tool code is not traced.
		if frame.f_code.co_filename != _SOURCE:
			return None
		if stop.is_set():
			raise Cancelled("Stopped.")
		if time.monotonic() > deadline:
			raise TimeoutError(f"The script ran longer than {SECONDS} seconds.")
		return watch

	try:
		program = compile(args["code"], _SOURCE, "exec")
	except SyntaxError as error:
		raise ValueError(f"The script does not compile, line {error.lineno}: {error.msg}") from None
	failure: str = ""
	sys.settrace(watch)
	try:
		exec(program, {"__name__": "__script__", "tool": tool, "print": show, "json": json, "re": re, "math": math})
	except Cancelled:
		raise
	except BaseException as error:
		# What was printed before the fault is still worth returning, with the script line that failed.
		lines: list[int] = [frame.lineno for frame in traceback.extract_tb(error.__traceback__) if frame.filename == _SOURCE]
		failure = f"\nScript stopped at line {lines[-1] if lines else '?'}: {type(error).__name__}: {error}"
	finally:
		sys.settrace(None)
	text: str = "".join(output)
	if len(text) > LIMIT:
		text = text[:LIMIT] + f"\n[{len(text) - LIMIT:,} more characters were printed. Print less, or summarise in the script.]"
	return (text + failure).strip() or "The script printed nothing. Use print() for what you need."
