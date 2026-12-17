import threading
from pathlib import Path

NAME: str = "browser_action"
DESCRIPTION: str = "Control an approved Chrome, Edge or Brave window. Search sends the query to the default search engine. Never close the last tab."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"action": ("string", "new, close, back, forward, refresh, search, navigate or youtube"),
	"query": ("string?", "Domain for navigate, search terms for search or youtube"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from urllib.parse import urlencode
	import uiautomation as auto
	import win32process
	from .._desktop import browserWindow, websiteHost
	from . import press_key

	grant = args["_desktop"]
	action: str = args["action"]
	keys: dict[str, str] = {"new": "Ctrl+T", "close": "Ctrl+W", "back": "browserback", "forward": "browserforward", "refresh": "F5", "search": "Ctrl+K", "navigate": "Ctrl+L", "youtube": "Ctrl+L"}
	if action not in keys:
		raise ValueError("Unknown browser action.")
	query: str = args.get("query", "").strip()
	if action in ("search", "youtube") and (not query or not query.isprintable()):
		raise ValueError("Say a single line of search terms.")
	if action == "navigate":
		query = "https://" + websiteHost(query) + "/"
	elif action == "youtube":
		query = "https://www.youtube.com/results?" + urlencode({"search_query": query})

	hwnd: int = grant.window(args, stop)
	pid: int = win32process.GetWindowThreadProcessId(hwnd)[1]
	if not browserWindow(hwnd):
		raise ValueError("Choose a Chrome, Edge or Brave browser window.")
	grant.activate(args, stop)
	keyArgs: dict = {"_desktop": grant, "_foreground": True, "window": args.get("window", grant.target), "key": keys[action]}
	with auto.UIAutomationInitializerInThread():
		if action == "close":
			strip = auto.ControlFromHandle(hwnd).TabControl(ClassName="TabContainer", searchDepth=9)
			if not strip.Exists(0.5, 0.05):
				raise ValueError("Could not verify the tab strip. No tab closed.")
			count: int = 0
			for tab in strip.GetChildren():
				if tab.ControlTypeName == "TabItemControl" and tab.ClassName == "Tab":
					count += 1
			if count < 2:
				raise ValueError("Only one tab is open. No tab closed.")

		press_key.run(path, keyArgs, stop, snapshots)
		if action in ("search", "navigate", "youtube"):
			for _ in range(20):
				stop.wait(0.05)
				grant.window(args, stop, True)
				field = auto.GetFocusedControl()
				if field and field.ProcessId == pid and field.ClassName == "OmniboxViewViews" and field.ControlTypeName == "EditControl":
					break
			else:
				raise ValueError("Could not focus the browser search bar.")

			# A page can contain its own text fields. Only the browser toolbar can receive the query.
			parent = field.GetParentControl()
			if not parent or parent.ClassName != "LocationBarView":
				raise ValueError("Could not verify the browser address bar.")
			value = field.GetPattern(auto.PatternId.ValuePattern)
			if not value or value.IsReadOnly:
				raise ValueError("The address bar is not editable.")
			grant.window(args, stop, True)
			value.SetValue(query)
			stop.wait(0.1)
			if not field.HasKeyboardFocus or value.Value != query:
				raise ValueError("Address bar text or focus changed. Nothing submitted.")
			keyArgs["key"] = "Enter"
			press_key.run(path, keyArgs, stop, snapshots)

	stop.wait(0.2)
	grant.check(stop)
	if action == "navigate":
		return "Navigation submitted."
	if action in ("search", "youtube"):
		return "Search submitted."
	return "Browser shortcut sent."
