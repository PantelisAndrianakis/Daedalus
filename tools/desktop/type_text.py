import threading
from pathlib import Path

NAME: str = "type_text"
DESCRIPTION: str = "Type literal Unicode text into the focused field. Focus it first."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"text": ("string", "Literal text"),
	"dictation": ("boolean?", "Require a focused, editable field and single-line text"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto
	from ..coding_tools import Cancelled

	grant = args["_desktop"]
	text: str = args["text"]
	if not text:
		raise ValueError("Provide text to type.")
	dictation: bool = args.get("dictation", False)
	if dictation and not text.isprintable():
		raise ValueError("Dictation accepts one line of printable text.")
	grant.activate(args, stop)
	with auto.UIAutomationInitializerInThread():
		focused = auto.GetFocusedControl()
		if not focused or focused.IsPassword:
			raise ValueError("No suitable focused field.")
		if dictation:
			if focused.ControlTypeName not in ("EditControl", "DocumentControl", "ComboBoxControl") or not focused.IsEnabled:
				raise ValueError("Focus a text field before dictating.")
			pattern = focused.GetPattern(auto.PatternId.ValuePattern)
			if pattern and pattern.IsReadOnly:
				raise ValueError("The focused field is read-only.")
			original: str = pattern.Value if pattern else ""
			expected: str | None = None
			if pattern and focused.ClassName.casefold() == "edit" and focused.NativeWindowHandle:
				import win32con
				import win32gui
				selection: int = win32gui.SendMessageTimeout(focused.NativeWindowHandle, win32con.EM_GETSEL, 0, 0, win32con.SMTO_ABORTIFHUNG, 250)[1]
				if selection & 0xffffffff != 0xffffffff:
					raw: bytes = original.encode("utf-16-le")
					left: int = (selection & 0xffff) * 2
					right: int = ((selection >> 16) & 0xffff) * 2
					expected = raw[:left].decode("utf-16-le") + text + raw[right:].decode("utf-16-le")

		for unit in memoryview(text.encode("utf-16-le")).cast("H"):
			if dictation and not focused.HasKeyboardFocus:
				raise ValueError("Field focus changed. Typing stopped.")
			grant.window(args, stop, True)
			if not auto.SendUnicodeChar(chr(unit)):
				raise Cancelled("Windows blocked text input. Check the field before continuing.")

			# Notepad can repeat the last Unicode packet when dictation outruns its input queue.
			if dictation and not 0xD800 <= unit <= 0xDBFF:
				if stop.wait(0.04):
					grant.check(stop)
		if dictation and pattern:
			for _ in range(5):
				grant.window(args, stop, True)
				if not focused.HasKeyboardFocus or focused.IsPassword:
					raise Cancelled("Field changed after typing. Check the text before continuing.")
				current: str = pattern.Value
				if expected is not None and current == expected and original != current:
					return f"Verified {len(text)} characters in the focused field."
				if expected is None and current != original:
					start: int = current.find(text)
					while start >= 0:
						end: int = start + len(text)
						if len(current) <= len(original) + len(text) and original.startswith(current[:start]) and original.endswith(current[end:]):
							return f"Verified {len(text)} characters in the focused field."
						start = current.find(text, start + 1)
				stop.wait(0.1)
			raise Cancelled("Could not confirm the dictated text. Check the field before continuing.")
	return f"Sent {len(text)} characters."
