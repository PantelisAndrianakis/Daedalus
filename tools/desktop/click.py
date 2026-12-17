import threading
from pathlib import Path

NAME: str = "click"
DESCRIPTION: str = "Click one visible control by exact name or ID, or use client-area x and y. For a fresh Calculator expression clear first, use button IDs, press equals once and compare the displayed expression and result with the request before capturing."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"x": ("integer?", "X from screenshot left"),
	"y": ("integer?", "Y from screenshot top"),
	"name": ("string?", "Exact accessible name"),
	"button": ("string?", "Unique button name, ignoring case, instead of coordinates or ID"),
	"number": ("integer?", "Recent number from inspect_window"),
	"id": ("string?", "Automation ID"),
	"cursor": ("boolean?", "Click at the current pointer"),
	"right": ("boolean?", "Use the secondary mouse button"),
	"double": ("boolean?", "Double click"),
	"expect": ("string?", "Check for this exact accessible name in the same window after clicking"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto
	import win32api
	import win32gui
	from .. import _outcome

	grant = args["_desktop"]
	if args.get("_reviewed"):
		from .._safety import describe
		grant.activate(args, stop)
		if describe(grant, args, stop, False) != args["_reviewed"]:
			raise ValueError("The reviewed click target changed. No click sent.")
	if "number" in args:
		from .._numbers import numbered
		with auto.UIAutomationInitializerInThread():
			numbered(grant, args, stop, args.get("window", grant.target))
	elif "button" in args:
		key: str = args["button"].strip().casefold()
		if not key:
			raise ValueError("Name a button to click.")
		withoutArticle: str = key.removeprefix("the ")
		labels: set[str] = {key, withoutArticle, key.removesuffix(" button"), withoutArticle.removesuffix(" button")}
		grant.activate(args, stop)
		match: dict | None = None
		with auto.UIAutomationInitializerInThread():
			for _, candidate in grant.controls(args, stop):
				if candidate["type"] not in ("ButtonControl", "SplitButtonControl"):
					continue
				label: str = candidate["name"].strip().casefold()
				if not label or label not in labels:
					continue
				if match:
					raise ValueError("Several buttons match. No click sent.")
				match = candidate

		if not match or not match["enabled"]:
			raise ValueError("No matching enabled button.")
		args.update(x=match["x"], y=match["y"])
	elif "name" in args or "id" in args:
		grant.activate(args, stop)
		with auto.UIAutomationInitializerInThread():
			item: dict | None = None
			for _, candidate in grant.controls(args, stop):
				if "name" in args and candidate["name"].casefold() != args["name"].casefold():
					continue
				if "id" in args and candidate["id"] != args["id"]:
					continue
				if item:
					raise ValueError("Several controls match. Specify a unique name or ID.")
				item = candidate
			if not item or not item["enabled"]:
				raise ValueError("No matching enabled control.")
			args.update(x=item["x"], y=item["y"])
	if (args.get("cursor") or args.get("double")) and "x" not in args and "y" not in args:
		hwnd = grant.window(args, stop, True)
		x, y = win32gui.ScreenToClient(hwnd, win32api.GetCursorPos())
		args.update(x=x, y=y)
	if args.get("_reviewed") and (args["x"], args["y"]) != (args["_reviewed"]["x"], args["_reviewed"]["y"]):
		raise ValueError("The reviewed control moved.")
	if "x" not in args or "y" not in args:
		raise ValueError("Specify both x and y or an accessible control.")

	grant.activate(args, stop)
	if args.get("expect"):
		with auto.UIAutomationInitializerInThread():
			if grant.match({"window": args.get("window", grant.target), "name": args["expect"]}, stop):
				raise ValueError("Expected control already visible. No click sent.")
	before: tuple = () if args.get("expect") else _outcome.observe(grant, args, stop)
	for index in range(2 if args.get("double") else 1):
		if index:
			stop.wait(0.06)
		hwnd: int = grant.movePointer(args, stop)
		down: int = 8 if args.get("right") else 2
		win32api.mouse_event(down, 0, 0)
		win32api.mouse_event(down * 2, 0, 0)

	evidence: str = ""
	if args.get("expect"):
		expected: dict = {"window": args.get("window", grant.target), "name": args["expect"]}
		try:
			with auto.UIAutomationInitializerInThread():
				for _ in range(10):
					stop.wait(0.15)
					grant.check(stop)
					if grant.match(expected, stop):
						evidence = " Expected control is visible."
						break
				else:
					raise ValueError("Expected control not found.")
		except Exception as error:
			grant.check(stop)
			raise _outcome.Cancelled(f"Click sent once. Verification failed. {error}") from error
	else:
		evidence = _outcome.verify(grant, args, stop, before)

	if win32gui.GetWindowText(hwnd) == "Calculator":
		if stop.wait(0.15):
			grant.check(stop)
		display: dict[str, str] = {}
		try:
			with auto.UIAutomationInitializerInThread():
				for _, control in grant.controls(args, stop):
					key: str = control["id"]
					if key in ("CalculatorExpression", "CalculatorResults"):
						display[key] = control["name"]
						if len(display) == 2:
							break
		except (OSError, ValueError):
			grant.check(stop)
		expression: str = display.get("CalculatorExpression") or "unavailable"
		result: str = display.get("CalculatorResults") or "unavailable"
		return f"Click sent.{evidence} Expression: {expression}\nDisplay: {result}\nCheck against the requested calculation. If incorrect, clear and re-enter. Do not repeat equals."
	return "Click sent." + evidence
