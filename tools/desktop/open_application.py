import threading
from pathlib import Path

NAME: str = "open_application"
DESCRIPTION: str = "Launch one installed Windows app by its display name without arguments. Requires Desktop Full control."
PARAMETERS: dict = {
	"app": ("string", "Installed app name, such as Notepad or Calculator"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import ctypes
	import subprocess
	import time
	import psutil
	import pythoncom
	import win32api
	import win32con
	from win32com.client import Dispatch
	from .._desktop import windows
	from .._phrases import FOLDERS

	grant = args["_desktop"]
	if grant.target:
		raise ValueError("Opening apps requires Desktop Full control.")
	key: str = args["app"].strip().casefold()
	if not key:
		raise ValueError("Name an installed application.")
	aliases: dict[str, str] = {"chrome": "google chrome", "edge": "microsoft edge", "explorer": "file explorer", "note pad": "notepad"}
	key = aliases.get(key, key)
	if key == "browser":
		buffer = ctypes.create_unicode_buffer(32768)
		length: ctypes.c_ulong = ctypes.c_ulong(len(buffer))
		if ctypes.windll.shlwapi.AssocQueryStringW(0x1000, 2, "https", "open", buffer, ctypes.byref(length)):
			raise ValueError("Set a default HTTPS browser in Windows Settings.")
		browsers: dict[str, str] = {"chrome.exe": "google chrome", "msedge.exe": "microsoft edge", "firefox.exe": "firefox", "brave.exe": "brave", "vivaldi.exe": "vivaldi", "opera.exe": "opera"}
		key = browsers.get(Path(buffer.value).name.casefold(), "")
		if not key:
			raise ValueError("Say the installed name of your default browser.")
	pythoncom.CoInitialize()
	try:
		shell = Dispatch("Shell.Application")
		if key in FOLDERS:
			folders: dict = {"downloads": "shell:Downloads", "documents": 5, "desktop": 16, "pictures": 39, "music": 13, "videos": 14}
			location = shell.NameSpace(folders[key])
			if location is None:
				raise ValueError("Windows could not find that folder.")
			pathName: str = location.Self.Path
			grant.check(stop)
			shell.Explore(pathName)
			if "_followWindow" not in args:
				return f"Opened {key}."
			for _ in range(30):
				stop.wait(0.15)
				grant.check(stop)
				for view in shell.Windows():
					if Path(view.FullName).name.casefold() != "explorer.exe":
						continue
					if Path(view.Document.Folder.Self.Path) != Path(pathName):
						continue
					for window in windows():
						if int(window.split(":")[-1]) == view.HWND:
							grant.window({"window": window}, stop, True)
							args["_followWindow"]["window"] = window
							return f"Opened {key}."
			raise ValueError("The folder opened without a verified foreground window. Remaining commands stopped.")
		folder = shell.NameSpace("shell:AppsFolder")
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
		if "_followWindow" in args:
			appId: str = match.ExtendedProperty("System.AppUserModel.ID") or ""
			executable: str = match.ExtendedProperty("System.Link.TargetParsingPath") or ""
			before: dict[str, str] = windows()
		grant.check(stop)
		if "_followWindow" in args and Path(executable).name.lower() in ("chrome.exe", "msedge.exe", "brave.exe") and Path(executable).is_absolute():
			subprocess.Popen([executable, "--new-window", "about:blank"])
		else:
			match.InvokeVerb()
	finally:
		pythoncom.CoUninitialize()

	if "_followWindow" not in args:
		return f"Requested launch of {label}."

	# Titles alone cannot distinguish the launched application from an unrelated document.
	deadline: float = time.monotonic() + 8
	previous: str = ""
	while time.monotonic() < deadline:
		stop.wait(0.1)
		grant.check(stop)
		candidate: str = ""
		for window in windows():
			if window in before:
				continue
			pid: int = int(window.split(":")[0])
			try:
				if "!" in appId:
					handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
					try:
						buffer: ctypes.Array = ctypes.create_unicode_buffer(256)
						size: ctypes.c_ulong = ctypes.c_ulong(len(buffer))
						result: int = ctypes.windll.kernel32.GetApplicationUserModelId(ctypes.c_void_p(int(handle)), ctypes.byref(size), buffer)
						if result or buffer.value != appId:
							continue
					finally:
						handle.Close()
				elif not executable or Path(psutil.Process(pid).exe()) != Path(executable):
					continue
			except (win32api.error, psutil.Error):
				continue
			if candidate:
				raise ValueError("Multiple matching windows opened. Remaining commands stopped.")
			candidate = window

		if not candidate or candidate != previous:
			previous = candidate
			continue

		target: dict = {"window": candidate}
		grant.activate(target, stop)
		stop.wait(0.25)
		grant.window(target, stop, True)
		args["_followWindow"].update(target)
		return f"Opened {label}."
	raise ValueError(f"Requested launch of {label}, but no new matching window took focus. Remaining commands stopped.")
