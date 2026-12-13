"""Assemble the main window and coordinate the Tk event loop."""
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk
from tools import _desktop, _logs, _plugin_exec, _plugins
from tools._goal import Goal
from tools.agents._team import Team

from chat.attachments import AttachmentControls
from chat.conversations import ConversationStore, chatTitle, loadConversations
from chat.generation import ChatGeneration
from chat import recall, schedules
from chat.gateway import Telegram, chatIds
from chat.providers import ProviderControls
from ui import lang
from ui.glow import Glow
from core.embedder import Embedder
from core import voice
from core.config import AUTO_PRESET, EventQueue, HERE, IS_WINDOWS, SETTINGS_PATH, UI_FONT, loadSettings
from core.server import ServerControls, serverReady, setPort
from core.updater import checkForUpdate
from ui.composer import Composer
from ui.dialogs import Dialogs
from ui.settings import DEFAULT_VOICE, SettingsPanel
from ui.sidebar import Sidebar
from ui.theme import EDGE, MUTED, PANEL, SHELL, TEXT, Theme, roundedPanel

class Launcher(Theme, Dialogs, Sidebar, Composer, SettingsPanel, ConversationStore, AttachmentControls, ProviderControls, ChatGeneration, ServerControls):
	def __init__(self, root: tk.Tk) -> None:
		self.root: tk.Tk = root
		self.plugins = _plugins.Manager(Path(HERE, "plugins"))
		self.firstRun: bool = not os.path.exists(SETTINGS_PATH)
		self.settings: dict = loadSettings()
		# Before the first widget: the translation hooks in where widgets take their text.
		lang.install(self.settings.get("language", "en"))
		setPort(self.settings["port"])
		self.events: EventQueue = queue.Queue()
		for folder in (self.plugins.root, Path(HERE, "llama.cpp"), Path(HERE, "backup"), Path(HERE, self.settings["models_dir"])):
			try:
				folder.mkdir(parents=True, exist_ok=True)
			except OSError as error:
				_logs.failure("daedalus", "Cannot create startup folder", error)
				self.events.put(("log", lang.tr("Cannot create {0}: {1}").format(folder, error)))

		self.proc: subprocess.Popen | None = None
		# True while generate_image or generate_video has llama-server stopped on purpose.
		self.serverPaused: bool = False
		self.busy: bool = False
		self.projects: dict[str, list[str]] = {}
		# True while the local model is asked what to remember from a finished reply.
		self.memoryBusy: bool = False
		# Per chat, the memories it was already given, so none is sent twice.
		self.recalled: dict[str, set[int]] = {}
		self.embedder: Embedder = Embedder(self.settings, self.events)
		self.draftProject: str = ""
		# The Telegram gateway: messages waiting for an idle window, chats whose next message starts a new chat, the chat whose running reply goes back to Telegram, and the approval a Telegram answer may settle.
		self.gateway: Telegram | None = None
		self.gatewayInbox: list[tuple[int, str]] = []
		self.gatewayNew: set[int] = set()
		self.gatewayTurn: str = ""
		self.pendingApproval: queue.Queue | None = None
		# The running local reply as training data, while Settings asks for it.
		self.trajectory: dict | None = None
		self.dragRow: str = ""
		self.dropRow: str = ""
		self.unread: set[str] = set()
		self.current: dict | None = None
		self.pendingImages: list[str] = []
		self.pendingSend: tuple | None = None
		# Chat id to the tools its review dialog was answered "Always in this chat" for. Memory only: a restart asks again.
		self.alwaysAllowed: dict[str, set[str]] = {}
		self.thumbnails: dict[str, ImageTk.PhotoImage | None] = {}
		self.stopEvent: threading.Event = threading.Event()
		self.goal: Goal | None = None
		self.goalArmed: bool = False
		# Where the stretch of reply text being typed out starts in the reply's content, and the timer that formats it.
		self.liveOffset: int | None = None
		self.liveTimer: str | None = None
		# The edits in the chat whose changed lines the reader opened.
		self.openDiffs: set[tuple[str, str]] = set()
		self.replyTip: tk.Label | None = None
		# Plan first: replies investigate and plan, with every changing tool switched off. Not kept across restarts.
		self.planning: bool = False
		self.chatBusy: bool = False
		# The conversation the running reply belongs to; others can be viewed meanwhile.
		self.busyChat: dict | None = None
		# For the working line in the chat: when the running reply started, characters it has streamed and the animation step.
		self.chatStarted: float = 0.0
		self.liveChars: int = 0
		self.dotFrame: int = 0
		# The queued line (from conversation["queued"]) Send now picked; it goes out once the stopped reply ends.
		self.sendAfterStop: str = ""
		self.desktop: _desktop.Grant | None = None
		self.team: Team | None = None
		self.autonomous: bool = self.settings["autonomous"] is True
		self.closing: bool = False
		self.reviewWindow: tk.Toplevel | None = None
		self.cliProc: subprocess.Popen | None = None
		# Context the running server loaded; compaction is off while it is 0.
		self.contextSize: int = 0

		root.title("Daedalus")
		with Image.open(os.path.join(HERE, "media", "daedalus.png")) as source:
			icon: Image.Image = source.convert("RGBA")
		root.iconphoto(True, *(ImageTk.PhotoImage(icon.resize((size, size), Image.Resampling.LANCZOS)) for size in (16, 32, 48, 256)))
		# A brown edge on every monitor while a reply is using the desktop tools; see pump. Made after iconphoto so it never carries the Tk feather icon.
		self.glow: Glow | None = None
		if IS_WINDOWS:
			# Made once the window is up: Glow's update_idletasks would otherwise map the unbuilt root as a white 200x200 square.
			root.after_idle(lambda: setattr(self, "glow", Glow(root)))
		if IS_WINDOWS:
			def darkCaption(event: tk.Event) -> None:
				if not isinstance(event.widget, (tk.Tk, tk.Toplevel)):
					return

				# Tk wraps the client window in a native frame that owns the caption.
				frameHandle: ctypes.c_void_p = ctypes.c_void_p(ctypes.windll.user32.GetParent(event.widget.winfo_id()))
				darkMode: ctypes.c_int = ctypes.c_int(1)
				captionColor: ctypes.c_int = ctypes.c_int(0x151212)
				setAttribute: Callable = ctypes.windll.dwmapi.DwmSetWindowAttribute
				if setAttribute(frameHandle, 20, ctypes.byref(darkMode), ctypes.sizeof(darkMode)) != 0:
					setAttribute(frameHandle, 19, ctypes.byref(darkMode), ctypes.sizeof(darkMode))

				setAttribute(frameHandle, 35, ctypes.byref(captionColor), ctypes.sizeof(captionColor))

			root.bind("<Map>", darkCaption, add="+")
			root.bind_class("Toplevel", "<Map>", darkCaption, add="+")

		root.geometry("1200x800")
		if self.settings["window_state"] == "fullscreen":
			root.attributes("-fullscreen", True)
			root.bind("<Escape>", lambda event: root.attributes("-fullscreen", False), add="+")
		elif self.settings["window_state"] == "zoomed":
			if IS_WINDOWS:
				root.state("zoomed")
			else:
				root.attributes("-zoomed", True)
		root.minsize(820, 520)
		root.configure(background=SHELL)
		style: ttk.Style = self.applyTheme(root)
		self.modelFile: tk.StringVar = tk.StringVar(value=self.settings["model_file"])
		try:
			self.conversations: list[dict] = loadConversations(self.projects)
			for conversation in self.conversations:
				if conversation["messages"]:
					first: str = conversation["messages"][0]["content"]
					if conversation["title"] == (first or "Image")[:40].replace("\n", " "):
						conversation["title"] = chatTitle(first)
		except (OSError, ValueError, TypeError, AttributeError) as error:
			root.update_idletasks()
			self.prompt("Cannot load conversations", str(error))
			raise

		if self.settings["memory"]:
			self.startMemory()
		self.chatModel: tk.StringVar = tk.StringVar(value=self.settings["chat_model"])
		notebook: ttk.Notebook = ttk.Notebook(root)
		notebook.pack(fill="both", expand=True)
		chatTab: ttk.Frame = ttk.Frame(notebook)
		settingsTab: ttk.Frame = ttk.Frame(notebook)
		notebook.add(chatTab, text="Chat")
		notebook.add(settingsTab, text="Settings")
		self.buildChat(chatTab, icon)
		root.bind("<FocusIn>", self.markRead, add="+")
		self.view.bind("<Map>", lambda event: root.after_idle(self.markRead, event), add="+")
		self.styleControls(style)
		self.buildSettings(root, style, notebook, chatTab, settingsTab)
		root.protocol("WM_DELETE_WINDOW", self.close)
		root.after(100, self.pump)
		root.after(60000, self.maintainLogs)
		root.after(20000, self.runSchedules)
		root.after(1500, self.runGateway)
		self.startGateway()
		# Escape stops a reply that is being read out.
		root.bind("<Escape>", lambda event: voice.hush(), add="+")
		last: str = self.settings["last_chat"] if self.rememberChat.get() else ""
		self.refreshList()
		if isinstance(last, str) and last and self.chatList.exists("chat:" + last):
			row: str = "chat:" + last
			self.chatList.selection_set(row)
			self.chatList.focus(row)
			self.chatList.see(row)
			self.onSelectChat(None)
			self.input.focus_set()
		else:
			self.newChat()

		def verifyPlugins() -> None:
			try:
				items: list[dict] = self.plugins.list()
			except (OSError, ValueError, TypeError, KeyError) as error:
				_logs.failure("daedalus", "Cannot read plugin registry", error)
				return
			for item in items:
				try:
					self.plugins.verify(item)
				except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
					_logs.failure("daedalus", "Startup plugin verification failed", error)

		threading.Thread(target=verifyPlugins, daemon=True).start()
		self.detect()
		if self.settings["auto_update"]:
			def askUpdate(sha: str) -> bool:
				# The check runs on its own thread; the question is shown by the window's thread and the answer comes back through a queue.
				answer: queue.Queue = queue.Queue()
				self.events.put(("update_ask", (sha, answer)))
				return answer.get()

			threading.Thread(target=checkForUpdate, args=(HERE, self.events, askUpdate), daemon=True).start()

	def maintainLogs(self) -> None:
		_logs.maintain()
		if _logs.warning:
			self.showChatStatus(_logs.warning)
		self.refreshAges()
		self.root.after(60000, self.maintainLogs)

	def startGateway(self) -> None:
		"""Start the Telegram gateway as Settings has it, replacing a running one."""
		if self.gateway:
			self.gateway.stop()
			self.gateway = None
		if not self.settings["telegram_on"]:
			self.gatewayNote.configure(text="Off.")
			return
		try:
			allowed: set[int] = chatIds(self.settings["telegram_chats"])
		except ValueError as error:
			self.gatewayNote.configure(text=str(error))
			return
		if not self.settings["telegram_token"]:
			self.gatewayNote.configure(text="Enter the bot token, then Apply.")
			return
		self.gatewayNote.configure(text="Connecting...")
		self.gateway = Telegram(self.settings["telegram_token"], allowed, self.events)
		self.gateway.start()

	def onGateway(self, chat: int, text: str) -> None:
		"""A message from an allowed Telegram chat: an answer to a waiting approval, a command, or a request to queue."""
		gateway: Telegram | None = self.gateway
		if gateway is None or chat not in gateway.allowed:
			return
		word: str = text.lower()
		mine: bool = self.chatBusy and self.busyChat is not None and self.busyChat["id"] == self.gatewayTurn and self.busyChat.get("telegram") == chat
		approvals: dict[str, bool | str] = {"yes": True, "y": True, "ok": True, "no": False, "n": False, "always": "always"}
		if mine and self.pendingApproval is not None and word in approvals:
			self.pendingApproval.put(approvals[word])
			self.pendingApproval = None
			# The same question is open on the PC; it was just answered.
			if self.reviewWindow:
				self.reviewWindow.destroy()
				self.reviewWindow = None
		elif word == "/stop":
			if mine:
				self.stopGenerating()
			gateway.send(chat, "Stopped." if mine else "Nothing of yours is running.")
		elif word == "/new":
			self.gatewayNew.add(chat)
			gateway.send(chat, "Your next message starts a new chat.")
		elif word in ("/start", "/help"):
			gateway.send(chat, lang.tr("Daedalus is listening. Write a request and the reply comes back here. /new starts a new chat, /stop stops the running reply. When a tool needs approval, answer yes, no or always."))
		elif len(self.gatewayInbox) >= 20:
			gateway.send(chat, "Too many requests are waiting. Try again later.")
		else:
			self.gatewayInbox.append((chat, text))
			if self.chatBusy:
				gateway.send(chat, "Another reply is running. Yours is next.")

	def runGateway(self) -> None:
		"""Send the oldest waiting Telegram request, in the chat that Telegram chat last used or a new one."""
		self.root.after(1500, self.runGateway)
		# ponytail: like a scheduled task, a request waits for an idle window and an empty message box, then the window switches to its chat.
		if not self.gatewayInbox or self.gateway is None or self.chatBusy or self.pendingSend or self.readingDrop or self.pendingImages or self.pendingDocuments or self.input.get("1.0", "end-1c").strip() or self.root.grab_current():
			return
		chat, text = self.gatewayInbox.pop(0)
		earlier: list[dict] = [] if chat in self.gatewayNew else [conversation for conversation in self.conversations if conversation.get("telegram") == chat]
		self.gatewayNew.discard(chat)
		row: str = "chat:" + max(earlier, key=lambda conversation: conversation["updated"])["id"] if earlier else ""
		if row and self.chatList.exists(row):
			self.chatList.selection_set(row)
			self.onSelectChat(None)
		else:
			self.newChat()
			self.current["telegram"] = chat
			self.current["title"] = "Telegram: " + chatTitle(text)
		self.gatewayTurn = self.current["id"]
		_logs.record("daedalus", "Telegram request started")
		self.sendText(text)

	def runSchedules(self) -> None:
		"""Send the scheduled request that is due, in a new chat of its project."""
		self.root.after(30000, self.runSchedules)
		# ponytail: a due request waits for an idle window and an empty message box, then the window switches to its new chat. Run it behind the open chat if that gets in the way.
		if self.chatBusy or self.pendingSend or self.readingDrop or self.pendingImages or self.pendingDocuments or self.input.get("1.0", "end-1c").strip() or self.root.grab_current():
			return
		try:
			item: dict | None = schedules.takeDue(datetime.now())
		except OSError as error:
			_logs.failure("daedalus", "Cannot read scheduled tasks", error)
			return
		if item is None:
			return
		_logs.record("daedalus", f"Scheduled task {item['id']} started")
		# A project deleted since the task was made leaves its runs without a project.
		self.newChat(item["project"] if item["project"] in self.projects else "")
		self.current["title"] = "Scheduled: " + chatTitle(item["prompt"])
		self.sendText(item["prompt"])

	def pump(self) -> None:
		if self.closing:
			return
		while not self.events.empty():
			item: tuple[str, object] = self.events.get()
			kind: str = item[0]
			value: object = item[1]
			if kind == "log":
				self.write(str(value))
			elif kind == "status":
				self.refreshModelLabel()
				# The context size arrives with the model, so the meter can only be drawn now.
				self.showContext()
				self.status.config(text=str(value))
				if not self.chatBusy and not self.pendingSend:
					self.showChatStatus(lang.tr("Model: {0}").format(value), transient=True)
			elif kind == "desktop_stop":
				_logs.record("desktop", "Emergency stop")
				if self.desktop is value:
					self.toggleDesktop()
					self.showChatStatus("Desktop Control stopped.")
			elif kind == "review":
				self.reviewTool(value)
			elif kind == "chat_delta":
				self.onChatDelta(value)
			elif kind == "chat_done":
				self.onChatDone(value)
			elif kind == "dictation":
				self.onDictation(value)
			elif kind == "download":
				self.onDownload(value)
			elif kind == "steer":
				value(self.takeQueued())
			elif kind == "media_setup":
				self.setupMedia(value[0], value[1], value[2])
			elif kind == "system":
				self.showSystem(value)
			elif kind == "files":
				repo, preferred, files = value
				if self.repo.get().strip() == repo:
					if preferred:
						self.modelFile.set(preferred)
					self.showFiles(files)
			elif kind == "progress":
				self.showProgress(value)
			elif kind == "goal_checkpoint":
				chatId, state = value
				if self.goal and self.goal.session == chatId and self.busyChat is not None:
					self.busyChat["goal"] = state
					try:
						self.saveConversation(self.busyChat)
					except OSError:
						self.goal.reason = lang.tr("Could not save checkpoint. Check disk space and permissions.")
						self.stopGenerating()
			elif kind == "chat_context":
				counted: dict | None = self.findConversation(value[0])
				# A chat not saved yet (still a draft) is only reachable as the open one.
				if counted is None and self.current and self.current["id"] == value[0]:
					counted = self.current
				if counted is not None and counted.get("context") is None:
					counted["context"] = value[1]
					self.showContext()
			elif kind == "chat_compacted":
				compacted: dict | None = self.findConversation(str(value))
				if compacted is not None:
					self.saveConversation(compacted)
					if compacted is self.current:
						self.renderConversation()
			elif kind == "llama_tag":
				self.llamaTag.set(str(value))
			elif kind == "gateway":
				self.onGateway(value[0], value[1])
			elif kind == "suggestion":
				# Kept on the reply, so it is still there when the chat is opened again.
				if value[1] is None:
					value[0].pop("suggestion", None)
				else:
					value[0]["suggestion"] = value[1]
					# The chat was saved when its reply ended, before this line existed. Saved again so the suggestion is there after a restart; not for a chat deleted meanwhile, which a save would bring back.
					if self.findConversation(value[2]["id"]) is value[2] and value[0] in value[2]["messages"]:
						try:
							self.saveConversation(value[2])
						except OSError as error:
							_logs.failure("daedalus", "Cannot save the chat with its suggestion", error)
				if self.current["messages"] and self.current["messages"][-1] is value[0]:
					self.suggestReply()
			elif kind == "recap":
				self.showChatStatus("")
				self.prompt(lang.tr("Recap: {0}").format(value[0]), value[1])
			elif kind == "update_ask":
				value[1].put(bool(self.prompt(lang.tr("Update Daedalus"), lang.tr("A newer version of Daedalus is available ({0}). Install it now?\n\nFiles of Daedalus that you changed yourself are replaced; the old ones are kept in the backup folder. The update is used after a restart.").format(value[0][:7]), "Update")))
			elif kind == "gateway_status":
				self.gatewayNote.configure(text=value)
			elif kind == "remote_test":
				self.remoteNote.configure(text=value, fg=MUTED)
			elif kind == "voices":
				self.voiceBox["values"] = [DEFAULT_VOICE, *value]
			elif kind == "model_lookup":
				self.onModelLookup(value)
			elif kind == "mcp_test":
				self.mcpStatus[value[0]] = value[1]
				self.refreshMcp()
			elif kind == "cli_status":
				self.cliStatus[value[0]].config(text=value[1])
			elif kind == "api_models":
				# Only an empty field is filled, so a list the user trimmed stays as it is.
				if not self.apiModelList.get().strip():
					self.apiModelList.set(value)
					self.saveFromUi()
			elif kind == "optimized":
				self.applyPreset(AUTO_PRESET)
				self.ctx.set(int(value))
		if self.pendingSend:
			if self.pendingSend != self.sendDraft() or self.chatBusy:
				self.stopGenerating()
			elif not self.busy:
				text: str = self.pendingSend[1].strip()
				self.pendingSend = None
				self.drawAction(self.actionHighlighted)
				if serverReady():
					self.submitDraft(text)
				else:
					self.showChatStatus("Model did not load. Your draft is still here. Check Settings for details.")
		if self.glow:
			# ponytail: 20 s after the last desktop tool covers the model's thinking between steps; longer gaps let the glow blink off.
			self.glow.show(self.chatBusy and self.desktop is not None and not self.desktop.revoked.is_set() and time.monotonic() - self.desktop.used < 20)
		self.root.after(50, self.pump)

	def runTask(self, target: Callable[[], None]) -> None:
		if self.busy:
			self.write("Busy, wait for the current task.")
			return
		self.busy = True

		def wrapper() -> None:
			try:
				target()
			except Exception as e:
				_logs.failure("daedalus", "Background task failed", e)
				self.events.put(("log", f"ERROR: {e}"))
				self.events.put(("status", "Error"))
			finally:
				self.busy = False

		threading.Thread(target=wrapper, daemon=True).start()

	def startMemory(self) -> None:
		"""Index the chats that changed since the last run, off the UI thread, and start the embedding server."""
		def index() -> None:
			for conversation in list(self.conversations):
				recall.quietly(recall.indexChat, conversation, self.chatPath(conversation["id"]).parent.name)

		threading.Thread(target=index, daemon=True).start()
		self.embedder.settings = self.settings
		self.embedder.start()
		if not self.embedder.modelPath().is_file() and not self.settings["embed_declined"]:
			# After the window is up: the offer is a dialog.
			self.root.after(1500, self.setupMemory)

	def close(self) -> None:
		from tools import _jobs

		if self.closing:
			return
		voice.hush()
		if self.gateway:
			self.gateway.stop()
		if self.desktop and self.desktop.revoked.is_set():
			self.settings["desktop_full"] = False
		self.closing = True
		backdrop: str = "#ff00ff" if IS_WINDOWS else SHELL
		bye: tk.Toplevel = tk.Toplevel(self.root, bg=backdrop, padx=1, pady=1)
		bye.withdraw()
		bye.overrideredirect(True)
		bye.transient(self.root)
		if IS_WINDOWS:
			bye.attributes("-transparentcolor", backdrop)
		surface: tk.Canvas = tk.Canvas(bye, bg=backdrop, highlightthickness=0, bd=0)
		surface.place(x=0, y=0, relwidth=1, relheight=1)
		surface.bind("<Configure>", lambda event: (surface.delete("outline"), roundedPanel(surface, 0, 0, event.width - 1, event.height - 1, 14, PANEL, EDGE)))
		tk.Label(bye, text="Bye!", font=(UI_FONT, 18, "bold"), bg=PANEL, fg=TEXT).pack(pady=(20, 4))
		tk.Label(bye, text="Closing Daedalus...", font=(UI_FONT, 10), bg=PANEL, fg=MUTED).pack(padx=52, pady=(0, 20))
		bye.update_idletasks()
		x: int = self.root.winfo_rootx() + (self.root.winfo_width() - bye.winfo_reqwidth()) // 2
		y: int = self.root.winfo_rooty() + (self.root.winfo_height() - bye.winfo_reqheight()) // 2
		bye.geometry(f"+{x}+{y}")
		bye.deiconify()
		bye.lift()
		bye.grab_set()
		deadline: float = time.monotonic() + 1.2

		def finish() -> None:
			try:
				self.disableDesktop()
				self.stopGenerating()
				if self.goal and not self.goal.answer and self.busyChat is not None:
					self.busyChat["goal"] = self.goal.snapshot()
					self.saveConversation(self.busyChat)
				_jobs.shutdown()
				self.embedder.stop()
				# Loaded only once an MCP tool ran; its servers would otherwise outlive the window.
				mcp = sys.modules.get("tools._mcp")
				if mcp is not None:
					mcp.shutdown()
				browser = sys.modules.get("tools.browser._session")
				if browser is not None:
					browser.shutdown()
				self.saveFromUi()
				self.stop()
				_logs.record("daedalus", "Application closed")
			except Exception:
				bye.destroy()
				self.closing = False
				self.root.after(50, self.pump)
				raise
			def endSessions() -> None:
				for session, name, sha in self.plugins.openSessions.copy():
					try:
						item = self.plugins.records().get(name)
						if item and item["enabled"] and item["sha"] == sha and "hook:SessionEnd" in item["permissions"]:
							result = _plugin_exec.execute(self.plugins.verify(item), "hook:SessionEnd", {"session_id": session, "reason": "other"}, threading.Event())
							if result.startswith("Blocked:"):
								_logs.failure("daedalus", "Plugin session end blocked")
					except Exception as error:
						_logs.failure("daedalus", "Plugin session end failed", error)

			if self.plugins.openSessions:
				threading.Thread(target=endSessions, daemon=False).start()
			self.root.after(max(0, int((deadline - time.monotonic()) * 1000)), self.root.destroy)

		self.root.after(100, finish)
