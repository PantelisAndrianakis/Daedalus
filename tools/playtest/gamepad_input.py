import threading
from pathlib import Path

NAME: str = "gamepad_input"
DESCRIPTION: str = "Full control only. Press one virtual Xbox button system-wide via optional vgamepad while the game has focus."
PARAMETERS: dict = {
	"window": ("string?", "Approved window ID, required in Full control"),
	"button": ("string", "A, B, X, Y, START, BACK or DPAD_UP, DPAD_DOWN, DPAD_LEFT, DPAD_RIGHT"),
	"ms": ("integer", "Duration in milliseconds, 1 to 10000"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import time
	from .._desktop import Grant
	from ._frames import bounded, wait

	grant: Grant = args["_desktop"]
	if grant.target:
		raise ValueError("Virtual gamepads broadcast system-wide and require Full control.")

	button: str = args["button"].upper()
	if button not in ("A", "B", "X", "Y", "START", "BACK", "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT"):
		raise ValueError("Unsupported Xbox button.")

	duration: int = bounded(args["ms"], 1, 10000)
	try:
		import vgamepad
	except (ImportError, OSError) as error:
		raise ValueError("Install vgamepad and its virtual controller driver.") from error

	grant.activate(args, stop)
	pad: vgamepad.VX360Gamepad = vgamepad.VX360Gamepad()
	try:
		grant.window(args, stop, True)
		pad.press_button(button=getattr(vgamepad.XUSB_BUTTON, "XUSB_GAMEPAD_" + button))
		pad.update()
		wait(args, stop, time.monotonic() + duration / 1000)
	finally:
		pad.reset()
		pad.update()

	return f"Released {button} after {duration} ms."
