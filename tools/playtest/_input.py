import json
import threading
import time

from PIL import Image

from .._desktop import Grant
from ._frames import bounded, difference, frame, wait

KEYS: dict[str, int] = {"space": 32, "enter": 13, "esc": 27, "escape": 27, "shift": 16, "tab": 9, "left": 37, "up": 38, "right": 39, "down": 40}
FIELDS: dict[str, set[str]] = {"key": {"key", "ms"}, "wait": {"ms"}, "click": {"x", "y"}, "move": {"x", "y"}, "assert_changed": {"threshold"}, "assert_stable": {"threshold"}}

def sequence(args: dict, stop: threading.Event, scenario: bool = False) -> str:
	import win32api

	steps: list[dict] = json.loads(args["steps"])
	if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
		raise ValueError("Provide 1 to 100 steps.")

	duration: int = 0
	assertions: int = 0
	for step in steps:
		if not isinstance(step, dict) or type(step.get("action")) is not str:
			raise ValueError("Each step requires an action.")

		action: str = step["action"]
		if action not in FIELDS or set(step) - {"action"} - FIELDS[action]:
			raise ValueError(f"Invalid action or fields for {action}.")

		if action in ("key", "wait"):
			duration += bounded(step.get("ms"), 1, 10000)
			if action == "key":
				key: str = step.get("key")
				if type(key) is not str or not key.isascii():
					raise ValueError("Expected an ASCII key name.")

				if len(key) == 1 and key.isalnum():
					step["code"] = ord(key.upper())
				elif key.lower() in KEYS:
					step["code"] = KEYS[key.lower()]
				else:
					raise ValueError("Use one letter, digit, arrow, space, enter, esc, shift or tab.")
		elif action in ("click", "move"):
			bounded(step.get("x"), 0, 65535)
			bounded(step.get("y"), 0, 65535)
		else:
			assertions += 1
			bounded(step.get("threshold", 1), 0, 100)

	if duration > 60000 or scenario != bool(assertions):
		raise ValueError("Limit timed steps to 60 seconds. Only game_playtest accepts assertions and requires at least one.")

	grant: Grant = args["_desktop"]
	grant.activate(args, stop)
	if scenario:
		previous: Image.Image = frame(args, stop)

	results: list[str] = []
	for index, step in enumerate(steps, 1):
		action = step["action"]
		grant.window(args, stop, True)
		if action == "key":
			code: int = step["code"]
			win32api.keybd_event(code, 0, 0, 0)
			try:
				wait(args, stop, time.monotonic() + step["ms"] / 1000)
			finally:
				win32api.keybd_event(code, 0, 2, 0)
		elif action == "wait":
			wait(args, stop, time.monotonic() + step["ms"] / 1000)
		elif action in ("click", "move"):
			point: tuple[int, int] = grant.point(dict(args, x=step["x"], y=step["y"]), stop)
			grant.window(args, stop, True)
			win32api.SetCursorPos(point)
			if action == "click":
				grant.window(args, stop, True)
				if win32api.GetCursorPos() != point:
					raise ValueError("Pointer moved.")

				win32api.mouse_event(2, 0, 0)
				win32api.mouse_event(4, 0, 0)
		else:
			current: Image.Image = frame(args, stop)
			change: float = difference(previous, current)
			limit: int = step.get("threshold", 1)
			results.append(f"Step {index} {action}: {change:.4f}% against {limit}%.")
			if (change > limit) != (action == "assert_changed"):
				return "FAIL " + "\n".join(results)

			previous = current

	grant.window(args, stop, True)
	if scenario:
		return "PASS " + "\n".join(results)

	return f"Completed {len(steps)} input steps."
