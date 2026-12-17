"""Compare approved accessibility state without retaining window contents."""
import os
import threading
import time
from contextlib import nullcontext
from typing import Any

from tools.coding_tools import Cancelled

# Track checked, expanded and selected states without treating focus or hover as success.
STATE_MASK: int = (1 << 4) | (1 << 10) | (1 << 23)

def observe(desktop: Any, args: dict, stop: threading.Event) -> int:
	windows: bool = os.name == "nt"
	if windows:
		import uiautomation as auto
		desktop.window(args, stop, True)
	else:
		desktop.guard()
	values: list[int] = []
	with auto.UIAutomationInitializerInThread() if windows else nullcontext():
		controls = desktop.controls(args, stop) if windows else desktop.controls()
		for node, item in controls:
			state: int = 0
			if windows:
				if item["type"] in ("CheckBoxControl", "RadioButtonControl", "TabItemControl"):
					pattern = node.GetPattern(auto.PatternId.TogglePattern)
					if pattern:
						state = int(pattern.ToggleState)
			else:
				state = node.state() & STATE_MASK
			values.append(hash((tuple(item.items()), state)))
			if len(values) >= 96:
				break
	return hash(tuple(values))

def verify(desktop: Any, args: dict, stop: threading.Event, before: int) -> str:
	deadline: float = time.monotonic() + 1.6
	while time.monotonic() < deadline:
		if stop.wait(0.15):
			raise Cancelled("Stopped after click.")
		try:
			if observe(desktop, args, stop) != before:
				return " Window controls changed."
		except Exception as error:
			raise Cancelled("Click sent once. Lost access to the target during verification. Check the result before continuing.") from error
	raise Cancelled("Click sent once. No change detected in the window controls. Stopped to avoid repeating the action.")
