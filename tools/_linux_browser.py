"""Use browser controls outside web content for navigation and verify the page before media actions."""
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from tools._desktop import websiteHost
from tools._linux import Desktop, Node, EDITABLE, ENABLED, FOCUSED, PREFIX, SHOWING
from tools.desktop.browser_action import PLAYER_KEYS, PLAYER_STATES

SHORTCUTS: dict[str, str] = {"new": "ctrl+t", "close": "ctrl+w", "back": "alt+left", "forward": "alt+right", "refresh": "f5", "search": "ctrl+k", "navigate": "ctrl+l", "youtube": "ctrl+l"}

def browserAction(desktop: Desktop, args: dict) -> str:
	action: str = args["action"]
	query: str = args.get("query", "").strip()
	if action in SHORTCUTS:
		if action == "close":
			tabs: int = 0
			for _, role, state in desktop.walk(desktop.frame, False):
				if role == "page tab" and state & SHOWING:
					tabs += 1
					if tabs == 2:
						break
			if tabs < 2:
				raise ValueError("Cannot confirm more than one visible browser tab.")

		if action in ("search", "youtube") and (not query or not query.isprintable()):
			raise ValueError("Say a single line of search terms.")
		if action == "navigate":
			query = "https://" + websiteHost(query) + "/"
		elif action == "youtube":
			query = "https://www.youtube.com/results?" + urlencode({"search_query": query})

		desktop.input.key(SHORTCUTS[action], desktop.keyboardFocus)
		if action not in ("search", "navigate", "youtube"):
			return "Browser shortcut sent."
		desktop.stop.wait(0.2)
		for field, role, state in desktop.walk(desktop.frame, False):
			if role not in ("text", "entry", "search box") or not state & FOCUSED or not state & EDITABLE:
				continue
			desktop.guard()
			if not field.obj.SetTextContents(query, dbus_interface=PREFIX + "EditableText", timeout=2):
				break
			if field.obj.GetText(0, -1, dbus_interface=PREFIX + "Text", timeout=1) != query:
				break
			if not field.state() & FOCUSED:
				break
			desktop.input.key("enter", desktop.keyboardFocus)
			return "Browser request submitted."
		raise ValueError("Cannot verify the browser address or search field.")

	if action not in PLAYER_KEYS and action not in PLAYER_STATES and action not in ("first_result", "next_video"):
		raise ValueError("Unknown browser action.")
	deadline: float = time.monotonic() + 12
	invoked: bool = False
	while time.monotonic() < deadline:
		desktop.stop.wait(0.25)
		desktop.guard()
		documents: list[Node] = [item for item, role, state in desktop.walk(desktop.frame, False) if role in ("document web", "document frame") and state & SHOWING]
		if len(documents) != 1:
			continue
		page: Node = documents[0]
		url = urlsplit(page.obj.GetAttributeValue("DocURL", dbus_interface=PREFIX + "Document", timeout=1))
		if url.hostname in ("consent.youtube.com", "consent.google.com") or (url.hostname == "www.google.com" and url.path.startswith("/sorry")):
			raise ValueError("Consent or verification required. Remaining commands stopped.")
		if url.scheme != "https" or url.netloc not in ("youtube.com", "www.youtube.com"):
			continue
		params: dict = parse_qs(url.query)
		video: str = params.get("v", [""])[0]
		watch: bool = url.path == "/watch" and bool(re.fullmatch(r"[A-Za-z0-9_-]{11}", video))
		if action == "first_result":
			if invoked and watch:
				return "Opened a YouTube video."
			if invoked or url.path != "/results" or (query and params.get("search_query") != [query]):
				continue
			for item, role, state in desktop.walk(page, False):
				if role != "link" or not state & ENABLED:
					continue
				attrs: dict = item.access.GetAttributes(timeout=1)
				if attrs.get("id") != "video-title":
					continue
				link = urlsplit(item.obj.GetURI(0, dbus_interface=PREFIX + "Hyperlink", timeout=1))
				if link.scheme != "https" or link.netloc not in ("www.youtube.com", "youtube.com") or link.path != "/watch":
					continue
				desktop.guard()
				item.invoke()
				invoked = True
				break
			continue
		if not watch:
			continue
		for item, role, state in desktop.walk(page, False):
			if role not in ("push button", "button") or not state & ENABLED:
				continue
			classes: list[str] = item.access.GetAttributes(timeout=1).get("class", "").split()
			label: str = re.sub(r"\s*\([^()]*\)$", "", item.property("Name")).strip().casefold()
			desktop.guard()
			if action == "next_video" and "ytp-next-button" in classes:
				item.invoke()
				return "Requested next video."
			if action in PLAYER_KEYS and "ytp-play-button" in classes:
				item.focus()
				desktop.stop.wait(0.1)
				if not item.state() & FOCUSED:
					raise ValueError("Cannot confirm player focus.")
				desktop.input.key(PLAYER_KEYS[action].lower(), desktop.keyboardFocus)
				return "Player shortcut sent."
			if action in PLAYER_STATES and any(name in classes for name in ("ytp-play-button", "ytp-mute-button", "ytp-fullscreen-button")):
				before, after, message = PLAYER_STATES[action]
				if label == after:
					return message
				if label == before and not invoked:
					item.invoke()
					invoked = True
					break
	raise ValueError("Cannot verify the YouTube page or player state. Remaining commands stopped.")
