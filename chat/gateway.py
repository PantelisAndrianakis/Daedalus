"""Talk to Daedalus from a phone: a Telegram bot that hands the messages of allowed chats to the window and sends the replies back. Long polling over HTTPS, so no public address is needed."""
import json
import threading
import urllib.error
import urllib.request

from tools import _logs
from ui import lang

# ponytail: Telegram only. Discord and Slack need a websocket client; add a class with the same start, stop and send when one is wanted.
API: str = "https://api.telegram.org"
# Telegram refuses messages longer than 4096 characters.
CHUNK: int = 4000

class Telegram:
	def __init__(self, token: str, allowed: set[int], events: object) -> None:
		self.token: str = token
		self.allowed: set[int] = allowed
		self.events = events
		self.stopped: threading.Event = threading.Event()

	def call(self, method: str, wait: int = 30, **parameters: object) -> object:
		"""One Bot API method. Faults name the reason only: the address holds the token."""
		request: urllib.request.Request = urllib.request.Request(f"{API}/bot{self.token}/{method}", data=json.dumps(parameters).encode("utf-8"), headers={"Content-Type": "application/json"})
		try:
			with urllib.request.urlopen(request, timeout=wait) as response:
				answer: dict = json.load(response)
		except urllib.error.HTTPError as error:
			raise ValueError("Telegram refused the bot token." if error.code in (401, 404) else f"Telegram answered {error.code}.") from None
		except (OSError, ValueError) as error:
			raise ValueError(f"Telegram cannot be reached: {type(error).__name__}.") from None
		if not isinstance(answer, dict) or not answer.get("ok"):
			raise ValueError("Telegram refused the request.")
		return answer.get("result")

	def send(self, chat: int, text: str) -> None:
		"""Send text to a chat, away from the caller's thread, in as many messages as it needs."""
		def work() -> None:
			try:
				for start in range(0, len(text), CHUNK):
					self.call("sendMessage", chat_id=chat, text=text[start:start + CHUNK])
			except ValueError as error:
				_logs.record("daedalus", "Telegram message not sent", error)

		if text.strip():
			threading.Thread(target=work, daemon=True).start()

	def start(self) -> None:
		threading.Thread(target=self.run, daemon=True).start()

	def stop(self) -> None:
		self.stopped.set()

	def run(self) -> None:
		try:
			me: object = self.call("getMe")
		except ValueError as error:
			self.events.put(("gateway_status", str(error)))
			return
		name: str = "@" + str(me.get("username", "bot")) if isinstance(me, dict) else lang.tr("the bot")
		self.events.put(("gateway_status", lang.tr("Connected as {0}.").format(name) + " " + lang.tr("Message it from an allowed chat." if self.allowed else "No chat is allowed yet: send /start to the bot, then enter the id it answers with.")))
		offset: int = 0
		while not self.stopped.is_set():
			try:
				updates: object = self.call("getUpdates", 40, offset=offset, timeout=25, allowed_updates=["message"])
			except ValueError as error:
				self.events.put(("gateway_status", f"{error} " + lang.tr("Trying again.")))
				self.stopped.wait(10)
				continue
			for update in updates if isinstance(updates, list) else []:
				offset = max(offset, update.get("update_id", 0) + 1)
				message: dict = update.get("message") or {}
				chat: object = (message.get("chat") or {}).get("id")
				text: object = message.get("text")
				if self.stopped.is_set() or type(chat) is not int:
					continue
				if chat not in self.allowed:
					# Strangers learn nothing but their own id, and only when they ask.
					if text == "/start":
						self.send(chat, lang.tr("This chat is not allowed yet. Its id is {0}. Enter it in Daedalus under Settings, Gateway.").format(chat))
				elif isinstance(text, str) and text.strip():
					self.events.put(("gateway", (chat, text.strip())))
				else:
					self.send(chat, lang.tr("Only text messages are read."))

def chatIds(text: str) -> set[int]:
	"""The allowed chat ids as typed in Settings: whole numbers separated by commas or spaces. Group ids are negative."""
	found: set[int] = set()
	for part in text.replace(",", " ").split():
		if not part.lstrip("-").isdigit():
			raise ValueError(f"{part} is not a chat id. Ids are whole numbers, separated by commas.")
		found.add(int(part))
	return found

if __name__ == "__main__":
	assert chatIds(" 12, -1005 7 ") == {12, -1005, 7} and chatIds("") == set()
	try:
		chatIds("12, me")
		raise AssertionError("accepted a name")
	except ValueError:
		pass
	print("gateway ok")
