"""Parse bounded voice actions before generic application, window and button names."""
import re
from tools._phrases import FOLDERS

KEYS: dict[str, str] = {
	"start of line": "Home", "end of line": "End", "select previous word": "Ctrl+Shift+Left", "select next word": "Ctrl+Shift+Right",
	"select to the start of the line": "Shift+Home", "select to the end of the line": "Shift+End", "copy selection": "Ctrl+C",
	"address bar": "Ctrl+L", "last tab": "Ctrl+9", "switch to last tab": "Ctrl+9", "reopen the last tab": "Ctrl+Shift+T",
}
STARTS: tuple = (*KEYS, "tab", "press", "right click", "right-click", "switch apps", "hide numbers", "record", "copy desktop", "copy full screen", "copy screenshot", "copy screen", "wait", "expect", "a bit more", "single click", "attach screenshot", "draw box", "draw line", "copy region", "copy box", "copy line")
ORDINALS: tuple[str, ...] = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")
UNITS: list[str] = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
NUMBERS: dict[str, int] = {word: index for index, word in enumerate(UNITS)}
for tens, prefix in ((20, "twenty"), (30, "thirty"), (40, "forty")):
	NUMBERS[prefix] = tens
	for unit in range(1, 10):
		NUMBERS[prefix + " " + UNITS[unit]] = tens + unit

def number(text: str, limit: int) -> int:
	value: int = int(text) if re.fullmatch("[0-9]{1,4}", text) else NUMBERS.get(text.replace("-", " "), 0)
	if not 1 <= value <= limit:
		raise ValueError(f"Choose a number from 1 to {limit}.")
	return value

def parse(command: str, key: str) -> tuple[str, dict] | None:
	if key.startswith(("copy region ", "draw box ", "draw line ", "copy box ", "copy line ")):
		match: re.Match | None = re.fullmatch(r"(?:copy|draw) (region|box|line) (?:from )?(\d{1,5}) (\d{1,5}) (?:to )?(\d{1,5}) (\d{1,5})", key)
		if not match:
			raise ValueError("Give two points, for example draw box 10 20 to 300 400.")
		points: dict = {"shape": match[1], "x": int(match[2]), "y": int(match[3]), "right": int(match[4]), "bottom": int(match[5])}
		if key.startswith("draw "):
			return "point_to", points
		return "screenshot", points | {"clipboard": True}
	if key in KEYS:
		return "press_key", {"key": KEYS[key]}
	if key in ("switch apps", "press alt+tab", "press alt tab"):
		return "switch_window", {"title": "", "cycle": True}
	tab: re.Match | None = re.fullmatch(r"(?:switch to|go to) (?:the )?(\w+) tab", key)
	if tab and tab[1] in (*ORDINALS, "last"):
		position: int = 9 if tab[1] == "last" else ORDINALS.index(tab[1]) + 1
		return "press_key", {"key": "Ctrl+" + str(position)}
	if key.startswith(("switch to tab ", "go to tab ", "tab ")):
		return "press_key", {"key": "Ctrl+" + str(number(key.partition("tab ")[2], 9))}
	if key.startswith("press ") and not key.endswith(" button"):
		shortcut: str = key[6:].removeprefix("the ").removesuffix(" key").removesuffix(" arrow")
		shortcut = re.sub(r"\b(?:control|primary)\b", "ctrl", shortcut)
		shortcut = re.sub(r"\b(?:windows|win|super)\b", "meta", shortcut)
		shortcut = shortcut.replace("page up", "pageup").replace("page down", "pagedown").replace("arrow ", "")
		function: re.Match | None = re.fullmatch(r"(.*\b)f (\w+)", shortcut)
		if function:
			shortcut = function[1] + "f" + str(number(function[2], 12))
		shortcut = re.sub(r"(?:\bplus|\+)$", "add", shortcut)
		shortcut = re.sub(r"\bminus$", "-", shortcut)
		shortcut = re.sub(r"\s*(?:\+|\bplus\b)\s*|\s+", "+", shortcut)
		if shortcut == "alt+tab":
			return "switch_window", {"title": "", "cycle": True}
		parts: list[str] = shortcut.split("+")
		modifiers: list[str] = parts[:-1]
		if len(set(modifiers)) != len(modifiers) or any(part not in ("ctrl", "shift", "alt", "meta") for part in modifiers):
			raise ValueError("Use Ctrl, Shift, Alt or Meta followed by one key.")
		if not re.fullmatch(r"[a-z0-9*/=-]|f(?:[1-9]|1[0-2])|left|right|up|down|pageup|pagedown|home|end|enter|tab|escape|esc|backspace|space|delete|insert|add", parts[-1]):
			raise ValueError("Unknown shortcut. Say press followed by a key or shortcut.")
		if parts[-1] == "add":
			shortcut = shortcut[:-3] + "+"
		return "press_key", {"key": shortcut.title()}
	if key in ("click", "single click", "right click", "right-click"):
		return "click", {"cursor": True, "right": key.startswith("right")}
	if key.startswith(("right click ", "right-click ")):
		offset: int = 15 if key[12:].startswith("on ") else 12
		return "click", {"right": True, "name": command[offset:].strip()}
	if key.startswith("click ") and key[6:].replace("-", " ") in NUMBERS:
		return "click", {"number": number(key[6:], 48)}
	if key.startswith("click number "):
		return "click", {"number": number(key[13:], 48)}
	if key == "hide numbers":
		return "inspect_window", {"hide": True}
	if key in ("copy desktop", "copy full screen"):
		return "screenshot", {"entire": True, "clipboard": True}
	if key.startswith(("record desktop ", "record full screen ")):
		duration: str = key.removeprefix("record desktop ").removeprefix("record full screen ")
		return "screenshot", {"entire": True, "record": number(duration.removesuffix(" seconds").removesuffix(" second"), 15)}
	if key.startswith("record "):
		return "screenshot", {"record": number(key[7:].removesuffix(" seconds").removesuffix(" second"), 15)}
	if key in ("copy screenshot", "copy screen", "copy screenshot to clipboard", "screenshot", "take a screenshot"):
		return "screenshot", {"clipboard": True}
	if key == "wait":
		return "wait_for", {"pause": True}
	if key.startswith("wait for "):
		return "wait_for", {"name": command[9:].strip(), "seconds": 4, "required": True}
	if key.startswith("expect "):
		return "verify_ui", {"name": command[7:].strip(), "required": True}
	scroll = re.fullmatch(r"scroll (up|down) ([0-9]+|a (?:little(?: bit)?|bit)(?: more)?|more|again)", key)
	if scroll:
		amount: int = 600
		if scroll[2].startswith("a "):
			amount = 200
		elif scroll[2].isdigit():
			amount = number(scroll[2], 3000)
		return "scroll", {"steps": (1 if scroll[1] == "up" else -1) * ((amount + 199) // 200)}
	if key.startswith(("open ", "launch ")):
		app: str = command.partition(" ")[2].removeprefix("up ").removeprefix("the ").removesuffix(" app")
		folder: str = app.casefold().removeprefix("my ").removesuffix(" folder")
		if folder in FOLDERS:
			return "open_application", {"app": folder}
		if app != command.partition(" ")[2]:
			return "open_application", {"app": app}
	return None
