import threading
from pathlib import Path

NAME: str = "open_application"
DESCRIPTION: str = "Launch one installed Windows app by its display name without arguments. Requires Desktop Full control."
PARAMETERS: dict = {
	"app": ("string", "Installed app name, such as Notepad or Calculator"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import pythoncom
	from win32com.client import Dispatch

	grant = args["_desktop"]
	if grant.target:
		raise ValueError("Opening apps requires Desktop Full control.")
	key: str = args["app"].strip().casefold()
	if not key:
		raise ValueError("Name an installed application.")
	aliases: dict[str, str] = {"chrome": "google chrome", "edge": "microsoft edge", "explorer": "file explorer", "note pad": "notepad"}
	key = aliases.get(key, key)
	pythoncom.CoInitialize()
	try:
		folder = Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
		match = None
		for item in folder.Items():
			grant.check(stop)
			if item.Name.casefold() != key or item.IsFolder:
				continue
			if match is not None:
				raise ValueError("Multiple installed apps have that name.")
			match = item

		if match is None:
			raise ValueError("No matching app. Use the installed name from the Start menu.")
		label: str = match.Name
		grant.check(stop)
		match.InvokeVerb()
		return f"Requested launch of {label}."
	finally:
		pythoncom.CoUninitialize()
