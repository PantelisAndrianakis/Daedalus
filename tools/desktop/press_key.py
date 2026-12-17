import threading
from pathlib import Path

NAME: str = "press_key"
DESCRIPTION: str = "Send a key or shortcut to the target, including +, -, *, /, Enter or Ctrl+A. For a fresh Calculator task clear with Esc, enter each key separately and press Enter once."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"key": ("string", "One key with optional Ctrl, Alt or Shift"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import win32api
	from .. import _outcome

	grant = args["_desktop"]
	shortcut: str = args["key"].strip().lower()
	if shortcut == "+" or shortcut.endswith("++"):
		shortcut = shortcut[:-1] + "plus"
	keys: list[str] = [key.strip() for key in shortcut.split("+")]
	modifiers: dict = {"ctrl": 17, "alt": 18, "meta": 91, "shift": 16}
	codes: dict = {"enter": 13, "tab": 9, "esc": 27, "escape": 27, "space": 32, "backspace": 8, "delete": 46, "left": 37, "up": 38, "right": 39, "down": 40, "home": 36, "end": 35, "pageup": 33, "pagedown": 34, "insert": 45}
	codes.update({f"f{i}": 111 + i for i in range(1, 13)})
	codes.update({"browserback": 166, "browserforward": 167})
	codes.update({"=": 187, "+": 107, "plus": 107, "add": 107, "-": 109, "minus": 109, "subtract": 109, "*": 106, "multiply": 106, "/": 111, "divide": 111, "decimal": 110})
	key: str = keys.pop()
	if key.startswith("numpad"):
		key = key[6:].lstrip("_ ")
		if len(key) == 1 and key in "0123456789":
			key = "num" + key
			codes[key] = 96 + int(key[-1])
	if len(key) == 1 and key.isascii() and key.isalnum():
		codes[key] = ord(key.upper())
	if key not in codes or len(keys) != len(set(keys)) or any(k not in modifiers for k in keys):
		raise ValueError("Unsupported shortcut.")
	if grant.target and ("alt" in keys or "meta" in keys or (key in ("esc", "escape") and "ctrl" in keys)):
		raise ValueError("System shortcuts require Full control.")

	if args.get("_foreground"):
		grant.window(args, stop, True)
	else:
		grant.activate(args, stop)
	observable: bool = not args.get("_foreground") and shortcut not in ("ctrl+s", "alt+tab", "alt+f4", "ctrl+w", "ctrl+n", "ctrl+shift+s", "ctrl+p", "esc", "escape") and "meta" not in keys
	before: tuple = _outcome.observe(grant, args, stop) if observable else ()
	held: list[int] = []
	grant.takeover.syntheticEscape = codes[key] == 27
	try:
		for code in [modifiers[k] for k in keys] + [codes[key]]:
			grant.window(args, stop, True)
			win32api.keybd_event(code, 0, 0, 0)
			held.append(code)
	finally:
		for code in reversed(held):
			win32api.keybd_event(code, 0, 2, 0)
		grant.takeover.syntheticEscape = False
	if observable:
		return "Shortcut sent." + _outcome.verify(grant, args, stop, before)
	return "Shortcut sent. Outcome not checked."
