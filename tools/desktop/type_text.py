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

		for unit in memoryview(text.encode("utf-16-le")).cast("H"):
			if dictation and not focused.HasKeyboardFocus:
				raise ValueError("Field focus changed. Typing stopped.")
			grant.window(args, stop, True)
			if not auto.SendUnicodeChar(chr(unit)):
				raise ValueError("Windows blocked text input.")

			# Notepad can repeat the last Unicode packet when dictation outruns its input queue.
			if dictation and not 0xD800 <= unit <= 0xDBFF:
				if stop.wait(0.04):
					grant.check(stop)
		if dictation and pattern:
			for _ in range(5):
				grant.window(args, stop, True)
				if not focused.HasKeyboardFocus or focused.IsPassword:
					raise Cancelled("Field changed after typing. Check the text before continuing.")
				if text in pattern.Value:
					return f"Verified {len(text)} characters in the focused field."
				stop.wait(0.1)
			raise Cancelled("Could not confirm the dictated text. Check the field before continuing.")
	return f"Sent {len(text)} characters."
