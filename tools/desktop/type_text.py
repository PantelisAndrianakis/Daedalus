import threading
from pathlib import Path

NAME: str = "type_text"
DESCRIPTION: str = "Type literal Unicode text into the focused field. Focus it first."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"text": ("string", "Literal text, up to 4000 characters"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto

	grant = args["_desktop"]
	text: str = args["text"]
	if not 1 <= len(text) <= 4000:
		raise ValueError("Choose 1 to 4000 characters.")
	grant.activate(args, stop)
	with auto.UIAutomationInitializerInThread():
		focused = auto.GetFocusedControl()
		if not focused or focused.IsPassword:
			raise ValueError("No suitable focused field.")
		for unit in memoryview(text.encode("utf-16-le")).cast("H"):
			grant.window(args, stop, True)
			if not auto.SendUnicodeChar(chr(unit)):
				raise ValueError("Windows blocked text input.")
	return f"Sent {len(text)} characters."
