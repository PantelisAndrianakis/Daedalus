import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

NAME: str = "browser_action"
DESCRIPTION: str = "Control an approved Chrome, Edge or Brave window. Search sends the query to the default search engine. Never close the last tab."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"action": ("string", "new, close, back, forward, refresh, search, navigate, youtube, first_result, pause, resume, next_video, mute, unmute, volume_up, volume_down, skip_10, rewind_10, full_screen or exit_full_screen"),
	"query": ("string?", "Domain for navigate, terms for search or youtube, expected YouTube search for first_result"),
}

PLAYER_STATES: dict[str, tuple[str, str, str]] = {
	"pause": ("pause", "play", "Video paused."),
	"resume": ("play", "pause", "Video playing."),
	"mute": ("mute", "unmute", "Video muted."),
	"unmute": ("unmute", "mute", "Video unmuted."),
	"full_screen": ("full screen", "exit full screen", "Video in full screen."),
	"exit_full_screen": ("exit full screen", "full screen", "Video out of full screen."),
}
PLAYER_KEYS: dict[str, str] = {
	"volume_up": "Up",
	"volume_down": "Down",
	"skip_10": "L",
	"rewind_10": "J",
}

def youtubePage(control: Any) -> tuple[str, str]:
	import uiautomation as auto

	pattern = control.GetPattern(auto.PatternId.ValuePattern)
	if not pattern:
		return "", ""
	url = urlsplit(pattern.Value)
	if control.ControlTypeName == "DocumentControl":
		if url.hostname in ("consent.youtube.com", "consent.google.com"):
			raise ValueError("YouTube is asking for a consent choice. Remaining commands stopped.")
		if url.hostname == "www.google.com" and url.path.startswith("/sorry/"):
			raise ValueError("Google is requesting verification. Remaining commands stopped.")
	if url.scheme != "https" or url.netloc not in ("www.youtube.com", "youtube.com"):
		return "", ""
	params: dict[str, list[str]] = parse_qs(url.query)
	if url.path == "/results":
		return "results", params.get("search_query", [""])[0]
	video: str = params.get("v", [""])[0]
	if url.path == "/watch" and re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
		return "watch", video
	return "", ""

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto
	import win32api
	import win32con
	import win32process
	from comtypes import COMError
	from .._desktop import browserWindow, websiteHost
	from . import press_key

	grant = args["_desktop"]
	action: str = args["action"]
	keys: dict[str, str] = {"new": "Ctrl+T", "close": "Ctrl+W", "back": "browserback", "forward": "browserforward", "refresh": "F5", "search": "Ctrl+K", "navigate": "Ctrl+L", "youtube": "Ctrl+L"}
	media: bool = action in PLAYER_STATES or action in PLAYER_KEYS or action in ("first_result", "next_video")
	if not media and action not in keys:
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
	with auto.UIAutomationInitializerInThread():
		if media:
			root = auto.ControlFromHandle(hwnd)
			deadline: float = time.monotonic() + 12
			video: str = ""
			waitForPlayer: float = 0
			invoked: bool = False
			while time.monotonic() < deadline:
				stop.wait(0.15)
				grant.window(args, stop, True)
				try:
					doc = root.DocumentControl(AutomationId="RootWebArea", searchDepth=12)
					if not doc.Exists(0.2, 0.05) or doc.IsOffscreen:
						continue
					parent = doc.GetParentControl()
					if not parent or parent.ClassName != "Chrome_RenderWidgetHostHWND":
						continue
					page, value = youtubePage(doc)
					if action == "first_result":
						if page != "results" or not value or (query and value != query):
							continue
					elif page != "watch":
						continue
					elif video and video != value:
						if action == "next_video" and invoked:
							return "Next video opened."
						raise ValueError("YouTube video changed. Playback commands stopped.")
					else:
						video = value
						if invoked and action == "next_video":
							continue

					# Ignore embedded documents and controls outside the main video player.
					pending: list = [doc]
					button = None
					for _ in range(650):
						if not pending or time.monotonic() >= deadline:
							break
						grant.check(stop)
						item = pending.pop()
						if item is not doc and item.ControlTypeName == "DocumentControl":
							continue
						if page == "results":
							if item.AutomationId == "video-title" and item.ControlTypeName == "HyperlinkControl" and "ytd-video-renderer" in item.ClassName.split():
								kind, target = youtubePage(item)
								if kind == "watch":
									button = item
									break
						elif item.AutomationId == "movie_player" and "html5-video-player" in item.ClassName.split():
							if action in PLAYER_KEYS:
								if item.IsOffscreen or not item.IsEnabled:
									raise ValueError("The YouTube player is not visible or enabled.")
								grant.window(args, stop, True)
								if not item.HasKeyboardFocus:
									item.SetFocus()
									stop.wait(0.1)

								# Arrow keys scroll the page and letters type into search fields outside the player.
								if youtubePage(doc) != (page, video) or not item.HasKeyboardFocus:
									raise ValueError("Could not focus the same YouTube player. No shortcut sent.")
								for modifier in (win32con.VK_CONTROL, win32con.VK_MENU, win32con.VK_SHIFT, win32con.VK_LWIN, win32con.VK_RWIN):
									if win32api.GetAsyncKeyState(modifier) & 0x8000:
										raise ValueError("Release the modifier keys and repeat the command.")

								keyArgs: dict = {"_desktop": grant, "_foreground": True, "window": args.get("window", grant.target), "key": PLAYER_KEYS[action]}
								press_key.run(path, keyArgs, stop, snapshots)
								return "YouTube player shortcut sent."

							for control, depth in auto.WalkControl(item, maxDepth=7):
								grant.check(stop)
								if time.monotonic() >= deadline:
									break
								if control.ControlTypeName not in ("ButtonControl", "HyperlinkControl"):
									continue
								classes: list[str] = control.ClassName.split()
								if action in ("full_screen", "exit_full_screen") and "ytp-fullscreen-button" in classes:
									button = control
									break
								if action == "next_video" and "ytp-next-button" in classes:
									button = control
									break
								if action in ("mute", "unmute") and ("ytp-volume-icon" in classes or "ytp-mute-button" in classes):
									button = control
									break
								if action in ("pause", "resume") and "ytp-play-button" in classes:
									button = control
									break
							break
						pending.extend(reversed(item.GetChildren()))

					if not button or not button.IsEnabled:
						continue
					if action not in ("first_result", "next_video"):
						label: str = button.Name.partition(" (")[0].strip().casefold()
						command, desired, confirmation = PLAYER_STATES[action]
						if label == desired:
							if action == "resume" and "playing-mode" not in item.ClassName.split():
								continue
							return confirmation
						if label != command or time.monotonic() < waitForPlayer:
							continue
						if action == "resume" and "buffering-mode" in item.ClassName.split():
							continue

					if invoked or youtubePage(doc) != (page, value):
						continue
					pattern = button.GetPattern(auto.PatternId.InvokePattern)
					if not pattern:
						continue
					if action == "first_result" and youtubePage(button) != ("watch", target):
						continue
					grant.window(args, stop, True)
					invoked = True
					pattern.Invoke()
					if action == "first_result":
						video = target
						action = "resume"
						invoked = False
						# Autoplay can start after the player first exposes its Play button.
						waitForPlayer = time.monotonic() + 1.5
						deadline = time.monotonic() + 12
				except COMError:
					# YouTube replaces controls while navigating. Never repeat an input on a stale element.
					continue

			if action == "resume" and video:
				raise ValueError("The YouTube video opened, but playback could not be confirmed. Remaining commands stopped.")
			raise ValueError("Could not verify the YouTube result or player state. Remaining commands stopped.")

		keyArgs: dict = {"_desktop": grant, "_foreground": True, "window": args.get("window", grant.target), "key": keys[action]}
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
