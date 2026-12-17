"""Chat layout, transcript, draft controls and permissions."""
import base64
import ctypes
import http.client
import json
import math
import os
import random
import re
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
import tkinter as tk
from urllib.parse import unquote, urlsplit
from pathlib import Path
from tkinter import font, ttk

from PIL import Image, ImageDraw, ImageTk
from tools import _bar_key, _desktop, _live, _logs, _plugin_turn, _workflows

from chat import recall
from chat.attachments import attachmentPreview
from chat.conversations import chatTitle
from chat.memory import apiMessages, chatTokens
from chat.providers import apiModels, cliModels
from core.embedder import EMBED_MODELS
from core.config import IS_WINDOWS, LOCAL_MODEL, NO_WINDOW, SETTINGS_PATH, UI_FONT, loadSettings, writeJson
from core import live_voice, mediagen, voice
from core.server import serverReady
ICON_FONT: str = "Segoe MDL2 Assets"
# Copy, Fork and Regenerate in that font, and the tick shown after a copy.
ICONS: dict[str, str] = {"Copy": "\ue8c8", "Fork": "\uf003", "Regenerate": "\ue72c", "Copied": "\ue73e"}

from ui import lang
from ui.theme import EDGE, MONO_FONT, MUTED, PANEL, SHELL, TEXT, WORKSPACE, insertMarkdown, roundedPanel

# Windows Tk uses Mod1 for Num Lock and a separate flag for Alt.
SHORTCUT_MODIFIERS: int = 0x20005 if IS_WINDOWS else 0x2000d
# A dictation clip stops by itself after this long, so a forgotten mic never records for ever.
DICTATION_SECONDS: int = 60
# Shown by /help. Answered here, never sent to a model.
HELP: str = """Commands
/workflow save find = find on page then type {{input}}
Run workflow find with a phrase | /workflow list | /workflow delete find
/help - this list
/compact - summarize older messages now to free context (local model)
/plugins - installed plugins and what they offer
/plugin install URL - add a plugin from a public GitHub repository
/plugin search WORDS - find a plugin skill, command or agent
/PLUGIN:COMPONENT - run one of them

Keys
Enter sends, Shift+Enter starts a new line
Click the speaker to listen and send after a pause. Click again or press Escape to stop voice chat.
Right-click the speaker for languages, interruption with headphones or optional cloud voice sessions. With a local vision model and Desktop enabled, use Screen off to start sharing while speaking.
Right-click Desktop for diagnostics, pointer tolerance and global activation. The default floating bar shortcut is Ctrl+Shift+Space. Say “copy desktop” only when you want to copy every display after manual approval.
Say "show numbers" then "click 2" within 20 seconds. After scrolling try "a little more". After pointing to a control say "click that".
Try "next tab", "zoom in", "find on page", "double click", "bold the selection" or "open downloads".
Up and Down recall your earlier messages
Ctrl+F or the magnifier finds text in the open chat
Ctrl+Alt+F12 revokes Windows control. In the Linux app use Ctrl+Shift+F12 or the Desktop button.

With one window approved, type or say scroll up, scroll down, screenshot, show controls or point to Save. Replace Save with a visible control name.
Turn on the speaker and say "click Save" or "press the Save button". Say "type Hello there" to enter text in a focused field. Dictation preserves punctuation and does not press Enter.
With Full control, say "open Notepad" or "switch to Calculator". Other voice shortcuts target the window active when speech starts.
Chain commands with "and" or "then", for example "open Notepad and type Hello World". After dictation, use "then" before the next command. An app must open a new window for the next action to use it.
Say "press Enter", "select all", "copy", "paste", "undo" or "save". Try "select all, copy, then paste" or "type Hello then press Enter".
In Chrome, Edge or Brave, say "new tab", "close tab", "go back", "go forward", "refresh" or "search for jazz". Try "open Chrome and search for jazz". Searches use the browser's default search engine. The last tab stays open.
Say "open YouTube", "go to google dot com" or "new tab then search YouTube for music". With Full control, a website command opens Chrome if no supported browser is active.
Try "search YouTube for jazz and play the first result then mute". On a YouTube video, say "pause", "resume", "next video", "mute" or "unmute". These commands affect only the player.
Say "volume up", "volume down", "skip ten seconds", "rewind ten seconds", "full screen" or "exit full screen". Try "skip 10 seconds then volume up and full screen".

While a reply runs
A message you send waits above the box. Send now stops the reply and sends it, Edit moves it back into the box, ✕ drops it.

Working with files
Give an absolute path, or set a working folder on the project. Drop images, PDFs, DOCX or text files onto the chat to attach them.

Below the transcript
Context shows how full the local model's context is; click it for the numbers. Ask first or Autonomous sets whether actions need your approval; Plan first makes the agent read and plan without changing anything. Goal keeps the agent working until the task is verified. Desktop lets it use windows."""

class Composer:
	def modelLabel(self, model: str) -> str:
		if model == LOCAL_MODEL:
			process: subprocess.Popen | None = self.proc
			file: str = process.args[2] if process and process.poll() is None else self.modelFile.get().strip()
			return re.sub(r"(?i)\.gguf$", "", Path(file).name) or "Local model"

		provider, _, identifier = model.partition(":")
		if not identifier:
			return provider.capitalize() + " (default)"

		if provider == "claude" and not identifier.startswith("claude-"):
			identifier = "claude-" + identifier

		if identifier.startswith(("claude-", "gemini-", "gpt-")):
			return identifier.replace("-", " ").title().replace("Gpt ", "GPT-")
		return identifier

	def refreshModelLabel(self, *args: str) -> None:
		self.modelDisplay.set(self.modelLabel(self.chatModel.get()) + "  ▾")

	def drawAction(self, highlighted: bool) -> None:
		self.actionHighlighted = highlighted
		self.sendButton.itemconfigure("action", image=self.actionImages[self.chatBusy or self.pendingSend is not None, highlighted])

	def toggleTalk(self) -> None:
		if self.talkDraft is not None:
			self.stopTalk()
			return
		if self.testingInput or self.recorder or self.transcribing or self.downloadBusy or self.pendingSend or self.readingDrop:
			self.showChatStatus("Finish the pending action before starting voice chat.", transient=True)
			return
		if self.input.get("1.0", "end-1c") or self.pendingImages or self.pendingDocuments or self.goalArmed:
			self.showChatStatus("Clear the draft and turn off Goal before starting voice chat.", transient=True)
			return
		if not voice.installed() or not voice.modelReady():
			self.setupVoice()
			return
		if not voice.speakCommand():
			self.showChatStatus(voice.SPEAK_HINT, transient=True)
			return

		self.talkDraft = self.sendDraft()
		self.talkPending = None
		self.talkMuted = False
		self.talkButton.configure(image=self.talkImages[True])
		self.pollTalk()

	def toggleView(self) -> None:
		if self.sharing:
			self.sharing.set()
			self.sharing = None
			if self.liveView:
				self.liveView.stop.set()
				self.liveView = None
			if self.liveConversation:
				self.liveConversation.view = None
			self.viewButton.configure(text="Live · Screen off" if self.liveConversation else "Screen off")
			return
		if self.liveConversation:
			grant = self.desktop
			if not grant or not grant.target:
				self.showChatStatus("Choose Desktop > One window before starting live voice to share a window.", transient=True)
				return
			provider: str = self.liveConversation.provider
			if not self.prompt(f"Share one window with {provider}?", f"{provider} receives images of the approved window about once a second, including private information. Focus it within three seconds. Losing focus ends sharing.", "Share"):
				return
			if not self.liveConversation or self.liveConversation.provider != provider or self.desktop is not grant or grant.revoked.is_set():
				return
			self.sharing = threading.Event()
			view = _live.View(grant, grant.target, self.sharing)
			self.liveView = view
			self.liveConversation.view = view
			self.viewButton.configure(text="Live · Screen on")
			self.root.after(3000, lambda: threading.Thread(target=view.sample, daemon=True).start() if self.liveView is view else None)
			return
		if self.talkDraft is None or not self.desktop or self.chatModel.get() != LOCAL_MODEL or not serverReady():
			self.showChatStatus("Start a local vision model, enable Desktop and turn on the speaker first.", transient=True)
			return
		if self.prompt("Share window during voice chat?", "Sample the approved window about once a second while you speak and during the reply. Each local model request for this question receives the latest image. Visible private information can appear in replies. Stop with Screen on or Escape.", "Share"):
			if not self.desktop or self.desktop.revoked.is_set() or self.talkDraft != self.sendDraft():
				return
			self.sharing = threading.Event()
			self.viewButton.configure(text="Screen on")

	def stopTalk(self) -> None:
		if self.liveConversation:
			actions = self.liveConversation.actions
			if actions:
				actions.cancel.set()
			self.liveConversation.stop.set()
			self.liveConversation = None
			self.viewButton.configure(text="Screen off")
		if self.sharing:
			self.toggleView()
		if self.talkDraft is None:
			return
		self.talkDraft = None
		self.speechOffset = 0
		self.speechTail = ""
		self.talkMuted = True
		if self.pendingSend and self.pendingSend is self.talkPending:
			self.stopGenerating()
		self.talkPending = None
		if self.talkTimer:
			self.root.after_cancel(self.talkTimer)
			self.talkTimer = None
		if self.talkTurn:
			self.talkTurn.stop.set()
			self.talkTurn = None
		voice.hush()
		self.talkButton.configure(image=self.talkImages[False])

	def streamSpeech(self) -> None:
		if voice.speaking() or self.stopEvent.is_set():
			return
		chunk: str = self.speechTail
		if self.chatBusy and self.busyChat is self.current:
			reply: dict = self.current["messages"][-1]
			if reply["role"] != "assistant":
				return
			remaining: str = reply["content"][self.speechOffset:]
			# Wait for the end of fenced code so the speech formatter can skip the entire block.
			for boundary in re.finditer(r"[.!?。！？](?:\s+|(?=[^\x00-\x7f]))", remaining):
				if remaining.count("```", 0, boundary.end()) % 2 == 0:
					chunk = remaining[:boundary.end()]
					break
		if not chunk:
			return
		self.speechTail = ""
		self.speechOffset += len(chunk)
		try:
			if voice.speechText(chunk):
				voice.speak(chunk, self.settings["speak_voice"])
		except (OSError, ValueError) as error:
			self.showChatStatus(str(error), transient=True)

	def pollTalk(self) -> None:
		self.talkTimer = None
		if self.talkDraft is None:
			return
		if IS_WINDOWS and not self.reviewWindow and not (self.desktop and self.desktop.monitoring) and ctypes.windll.user32.GetAsyncKeyState(27) & 0x8000:
			self.stopTalk()
			return
		if self.closing or not self.current or self.readingDrop or (self.desktop and self.desktop.revoked.is_set()):
			self.stopTalk()
			return
		if not self.pendingSend and self.sendDraft() != self.talkDraft:
			self.stopTalk()
			return

		if self.liveConversation:
			if self.liveConversation.stop.is_set() or self.chatBusy or self.pendingSend or self.reviewWindow:
				error: str = self.liveConversation.error
				self.stopTalk()
				if error:
					self.showChatStatus(error, transient=True)
				return
			if self.liveView and self.liveView.error:
				self.toggleView()
				self.showChatStatus("Window sharing ended. Live microphone remains on.", transient=True)
			live = self.liveConversation
			if live.toolsDisabled:
				live.toolsDisabled = False
				self.showChatStatus("Live connection interrupted. Reconnecting audio only. Restart to allow desktop requests.", transient=True)
			actions = live.actions
			if actions and (self.planning or self.desktop is not actions.grant or self.current["id"] != actions.session):
				self.stopTalk()
				return
			if actions and not actions.pending.empty():
				cancel, expiry, description, decision = actions.pending.get_nowait()
				if not cancel.is_set() and time.monotonic() < expiry:
					window = self.dialog("Review live command")
					ttk.Label(window, text=live.provider + " requests one action. Only status is shared.\n\n" + description, wraplength=460, justify="left").pack(padx=22, pady=12)
					def finish(approved: bool) -> None:
						if window.winfo_exists():
							window.destroy()
							decision.put(approved and self.liveConversation is live and self.desktop is actions.grant and not self.planning and not self.chatBusy and self.current and self.current["id"] == actions.session and not live.stop.is_set())
					def checkReview() -> None:
						if cancel.is_set() or time.monotonic() >= expiry or self.liveConversation is not live:
							finish(False)
						else:
							window.after(100, checkReview)
					deny = ttk.Button(window, text="Decline", command=lambda: finish(False))
					deny.pack(side="left", padx=22, pady=16)
					ttk.Button(window, text="Allow once", command=lambda: finish(True)).pack(side="right", padx=22)
					window.protocol("WM_DELETE_WINDOW", lambda: finish(False))
					window.bind("<Escape>", lambda event: finish(False))
					window.after(100, checkReview)
					self.talkTimer = self.root.after(100, self.pollTalk)
					self.showDialog(window, deny)
					return
			self.talkTimer = self.root.after(100, self.pollTalk)
			return
		if self.reviewWindow:
			self.talkTimer = self.root.after(150, self.pollTalk)
			return
		turn: voice.VoiceTurn | None = self.talkTurn
		if turn and turn.interrupted.is_set():
			self.speechTail = ""
			if self.chatBusy:
				if not self.stopEvent.is_set():
					self.stopGenerating()
				self.talkTimer = self.root.after(100, self.pollTalk)
				return
		else:
			self.streamSpeech()
		listenDuringReply: bool = self.interruptSpeech and (voice.speaking() or turn is not None)
		if (self.chatBusy and not listenDuringReply) or self.pendingSend or (not self.interruptSpeech and voice.speaking()):
			if self.liveView:
				self.liveView.stop.set()
				self.liveView = None
			if turn:
				turn.stop.set()
				self.talkTurn = None
			self.talkTimer = self.root.after(300, self.pollTalk)
			return

		if turn is None:
			turn = voice.VoiceTurn()
			turn.language = self.commandLanguage
			turn.interrupt = self.interruptSpeech
			self.talkTurn = turn
			activeWindow: Callable[[], str] | None = _desktop.activeWindow if _desktop.fullAccess(self.desktop, self.current["id"]) else None
			if activeWindow and not IS_WINDOWS:
				activeWindow = self.desktop.activeWindow
			if self.desktop and self.desktop.target:
				target: str = self.desktop.target
				activeWindow = lambda: target
			threading.Thread(target=turn.listen, args=(activeWindow,), daemon=True).start()
		elif self.sharing and turn.window and not self.liveView and not turn.done.is_set():
			self.liveView = _live.View(self.desktop, turn.window, self.sharing)
			threading.Thread(target=self.liveView.sample, daemon=True).start()
		elif turn.done.is_set():
			self.talkTurn = None
			if turn.error:
				self.stopTalk()
				self.showChatStatus(turn.error, transient=True)
				return
			text: str = turn.text.strip()
			if text.startswith("/"):
				self.stopTalk()
				self.showChatStatus("Type slash commands manually.", transient=True)
				return
			if text:
				self.input.insert("1.0", text)
				self.sendingVoice = True
				try:
					self.send(voiceWindow=turn.window or "")
				finally:
					self.sendingVoice = False
				self.talkPending = self.pendingSend
			if self.liveView:
				self.liveView.stop.set()
				self.liveView = None
			self.talkTimer = self.root.after(100, self.pollTalk)
			return

		self.talkTimer = self.root.after(100, self.pollTalk)

	def startDictation(self) -> None:
		"""First click records the microphone, the second transcribes the clip into the message box."""
		if self.testingInput or self.transcribing:
			return
		self.stopTalk()
		# The microphone would record a reply that is being read out.
		voice.hush()
		if self.recorder is not None:
			self.finishDictation()
			return
		if self.downloadBusy:
			self.showChatStatus("Wait for the running download to finish.", transient=True)
			return
		if not voice.installed() or not voice.modelReady():
			self.setupVoice()
			return

		recorder: voice.Recorder = voice.Recorder()
		try:
			recorder.start()
		except OSError as error:
			_logs.record("daedalus", "Dictation could not record", error)
			self.showChatStatus(lang.tr("Cannot record: {0}").format(error), transient=True)
			return

		self.recorder = recorder
		self.micButton.configure(image=self.micImages[True])
		self.input.focus_set()
		self.showChatStatus("Recording. Click the mic again to stop.")
		self.root.after(DICTATION_SECONDS * 1000, lambda: self.finishDictation() if self.recorder is recorder else None)

	def finishDictation(self) -> None:
		recorder: voice.Recorder = self.recorder
		self.recorder = None
		self.micButton.configure(image=self.micImages[False])
		try:
			clip: Path = recorder.stop()
		except OSError as error:
			self.showChatStatus(str(error), transient=True)
			return

		self.transcribing = True
		self.showChatStatus("Transcribing...")

		def work() -> None:
			try:
				self.events.put(("dictation", ("TEXT", voice.transcribe(clip))))
			except Exception as error:
				# Any failure, from a missing package to a failed model download, must still release the mic button.
				_logs.record("daedalus", "Dictation transcription failed", error)
				self.events.put(("dictation", ("ERROR", lang.tr("Transcription failed: {0}").format(error))))
			finally:
				clip.unlink(missing_ok=True)
				self.events.put(("dictation", ("DONE", "")))

		threading.Thread(target=work, daemon=True).start()

	def onDictation(self, value: tuple) -> None:
		kind: str = value[0]
		text: str = value[1]
		if kind == "DONE":
			self.transcribing = False
		elif kind == "ERROR":
			self.showChatStatus(text, transient=True)
		elif not text:
			self.showChatStatus("No speech recognized.", transient=True)
		else:
			before: str = self.input.get("insert-1c") if self.input.compare("insert", ">", "1.0") else ""
			self.input.insert("insert", (" " if before and not before.isspace() else "") + text)
			self.input.see("insert")
			self.showChatStatus("Voice text added. Review it before sending.", transient=True)

	def setupVoice(self) -> None:
		"""One-time download of faster-whisper and the Listen model chosen in Settings."""
		size: str = voice.LISTEN_MODELS[voice.MODEL][2]
		needs: str = lang.tr("the {0} speech model ({1})").format(voice.MODEL, size) if voice.installed() else lang.tr("the faster-whisper package (about 100 MB) and the {0} speech model ({1})").format(voice.MODEL, size)

		def work(status: Callable[[str], None], progress: Callable[[int, int], None]) -> None:
			if not voice.installed():
				voice.install(status)
			status("Downloading the speech model...")
			voice.downloadModel(progress)

		self.downloadWindow("Voice input", lang.tr("Voice input runs offline on this computer. It needs a one-time download of {0}.").format(needs), work, "Voice input is ready. Click the mic to record.", lambda completed: self.testAccess(11) if completed and not self.closing else None)

	def setupMemory(self) -> None:
		"""One-time download of the model that finds memories by meaning."""
		if self.downloadBusy or self.embedder.modelPath().is_file() or not self.settings["memory"]:
			return
		began: list[bool] = []

		def work(status: Callable[[str], None], progress: Callable[[int, int], None]) -> None:
			began.append(True)
			status("Downloading the memory model...")
			self.embedder.download(progress)

		def finish(completed: bool) -> None:
			if completed:
				self.embedder.start()
				self.refreshMediaNotes()
			elif not began:
				# Turned down, not failed: do not ask again at every launch.
				self.settings["embed_declined"] = True
				writeJson(Path(SETTINGS_PATH), {**loadSettings(), "embed_declined": True})

		self.downloadWindow("Memory", lang.tr("Long-term memory finds earlier chats by meaning with a small model that runs offline on this computer's CPU, about 1 GB of RAM for the smallest. It needs a one-time download of {0}. Without it memory still works by matching words.").format(next((f"{name} ({size})" for name, (repo, file, size) in EMBED_MODELS.items() if file == self.settings["embed_file"]), self.settings["embed_file"])), work, "Memory search by meaning is ready.", finish)

	def setupMedia(self, kind: str, label: str, finish: Callable[[bool], None] | None = None) -> None:
		"""One-time download of stable-diffusion.cpp and the image or video model label."""
		def work(status: Callable[[str], None], progress: Callable[[int, int], None]) -> None:
			mediagen.install(status, progress)
			status(lang.tr("Downloading {0}...").format(label))
			mediagen.download(kind, label, progress)

		self.downloadWindow(f"{kind.capitalize()} generation", mediagen.describe(kind, label), work, f"{label} is ready.", finish)

	def downloadWindow(self, title: str, text: str, work: Callable, done: str, finish: Callable[[bool], None] | None = None) -> None:
		"""Offer a one-time download with progress. work(status, progress) runs on a thread and carries on if the window is hidden; finish learns whether it completed."""
		if self.downloadBusy:
			self.showChatStatus("Another download is still running.", transient=True)
			if finish is not None:
				finish(False)
			return

		window: tk.Toplevel = self.dialog(title)
		ttk.Label(window, text=text, wraplength=440, justify="left", foreground=MUTED).pack(anchor="w", padx=22)
		self.downloadBar: ttk.Progressbar = ttk.Progressbar(window, maximum=1000, length=440)
		self.downloadBar.pack(fill="x", padx=22, pady=(16, 6))
		self.downloadStatus: ttk.Label = ttk.Label(window, text="", foreground=MUTED, wraplength=440, justify="left")
		self.downloadStatus.pack(anchor="w", padx=22)
		bar: ttk.Frame = ttk.Frame(window)
		bar.pack(fill="x", padx=22, pady=20)
		self.downloadStart: ttk.Button = ttk.Button(bar, text="Download", style="Apply.TButton")
		self.downloadStart.pack(side="right")
		close: ttk.Button = ttk.Button(bar, text="Cancel", style="Action.TButton", command=window.destroy)
		close.pack(side="right", padx=8)
		self.downloadDone = done
		self.downloadFinish = finish

		def run() -> None:
			try:
				work(lambda line: self.events.put(("download", ("STATUS", line))), lambda received, total: self.events.put(("download", ("BYTES", (received, total)))))
				self.events.put(("download", ("DONE", "")))
			except Exception as error:
				_logs.record("daedalus", lang.tr("{0} download failed").format(title), error)
				self.events.put(("download", ("ERROR", lang.tr("Download failed: {0}").format(error))))

		def begin() -> None:
			self.downloadBusy = True
			self.downloadStart.state(["disabled"])
			# The download carries on in the background if the window is hidden.
			close.configure(text="Hide")
			self.downloadBar.configure(mode="indeterminate")
			self.downloadBar.start(12)
			self.downloadStatus.configure(text="Starting the download...")
			threading.Thread(target=run, daemon=True).start()

		self.downloadStart.configure(command=begin)
		self.downloadOpen = window
		self.showDialog(window, self.downloadStart)
		self.downloadOpen = None
		if not self.downloadBusy:
			self.endDownload(False)

	def endDownload(self, completed: bool) -> None:
		finish: Callable[[bool], None] | None = self.downloadFinish
		self.downloadFinish = None
		if finish is not None:
			finish(completed)

	def onDownload(self, value: tuple) -> None:
		kind: str = value[0]
		window: tk.Toplevel | None = self.downloadOpen
		if kind == "DONE" or (kind == "ERROR" and window is None):
			self.downloadBusy = False
			if window is not None:
				window.destroy()
			self.showChatStatus(self.downloadDone if kind == "DONE" else value[1], transient=kind == "DONE")
			self.endDownload(kind == "DONE")
			return
		if window is None:
			return
		if kind == "STATUS":
			self.downloadStatus.configure(text=value[1][:120])
			return

		# Byte counts or an error end the busy animation.
		if str(self.downloadBar.cget("mode")) == "indeterminate":
			self.downloadBar.stop()
			self.downloadBar.configure(mode="determinate", value=0)
		if kind == "ERROR":
			self.downloadBusy = False
			self.downloadStatus.configure(text=value[1])
			self.downloadStart.configure(text="Retry")
			self.downloadStart.state(["!disabled"])
			return

		received: int = value[1][0]
		total: int = value[1][1]
		scale: tuple[float, str] = (1e9, "GB") if total >= 2e9 else (1e6, "MB")
		self.downloadBar.configure(value=1000 * received / total)
		self.downloadStatus.configure(text=lang.tr("Downloading: {0:.1f} of {1:.1f} {2} ({3:.0f}%)").format(received / scale[0], total / scale[0], scale[1], 100 * received / total))

	def buildChat(self, tab: ttk.Frame, icon: Image.Image) -> None:
		panes: ttk.PanedWindow = ttk.PanedWindow(tab, orient="horizontal")
		panes.pack(fill="both", expand=True, padx=(0, 8), pady=8)
		self.buildSidebar(tab, panes)
		surface: tk.Canvas = tk.Canvas(panes, bg=SHELL, highlightthickness=0)
		panes.add(surface, weight=1)
		main: tk.Frame = tk.Frame(surface, bg=WORKSPACE)
		main.place(x=6, y=6, relwidth=1, relheight=1, width=-12, height=-12)

		def drawWorkspace(event: tk.Event) -> None:
			surface.delete("outline")
			roundedPanel(surface, 1, 1, event.width - 1, event.height - 1, 15, WORKSPACE, "#202024")

		surface.bind("<Configure>", drawWorkspace)
		self.showThinking: tk.BooleanVar = tk.BooleanVar(value=self.settings["show_thinking"])
		viewFrame: tk.Frame = tk.Frame(main, bg=WORKSPACE)
		self.welcome: tk.Frame = tk.Frame(viewFrame, bg=WORKSPACE)
		logos: dict[bool, ImageTk.PhotoImage] = {maximized: ImageTk.PhotoImage(icon.resize((size, size), Image.Resampling.LANCZOS)) for maximized, size in ((False, 86), (True, 144))}
		logo: tk.Label = tk.Label(self.welcome, image=logos[False], bg=WORKSPACE)
		logo.pack(pady=(0, 18))

		def resizeLogo(event: tk.Event) -> None:
			maximized: bool = bool(self.root.attributes("-fullscreen")) or (self.root.state() == "zoomed" if IS_WINDOWS else bool(self.root.attributes("-zoomed")))
			if str(logo.cget("image")) != str(logos[maximized]):
				logo.configure(image=logos[maximized])

		viewFrame.bind("<Configure>", resizeLogo)
		tk.Label(self.welcome, text="Welcome back. Where should we pick up?", font=(UI_FONT, 17), bg=WORKSPACE, fg=TEXT).pack()
		viewFrame.pack(fill="both", expand=True, pady=(14, 0))
		# Find in the open chat (Ctrl+F): a magnifier floating over the transcript's top right corner; a click opens the box to its left.
		self.findBar: tk.Frame = tk.Frame(main, bg=WORKSPACE)
		findIcon: tk.Canvas = tk.Canvas(self.findBar, width=26, height=26, bg=WORKSPACE, highlightthickness=0, cursor="hand2")
		findIcon.pack(side="right")
		findIcon.create_oval(6, 5, 16, 15, outline=MUTED, width=2, tags="glass")
		findIcon.create_line(15, 14, 21, 20, fill=MUTED, width=2, capstyle="round", tags="handle")

		def tintFind(colour: str) -> None:
			findIcon.itemconfigure("glass", outline=colour)
			findIcon.itemconfigure("handle", fill=colour)

		findIcon.bind("<Enter>", lambda event: tintFind(TEXT))
		findIcon.bind("<Leave>", lambda event: tintFind(MUTED))
		findIcon.bind("<Button-1>", lambda event: self.hideFind() if self.findTools.winfo_manager() else self.showFind())
		# The part the magnifier opens and closes.
		self.findTools: tk.Frame = tk.Frame(self.findBar, bg=WORKSPACE)
		self.findEntry: ttk.Entry = ttk.Entry(self.findTools, style="Settings.TEntry", width=30)
		self.findEntry.pack(side="left")
		self.findCount: tk.Label = tk.Label(self.findTools, bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9))
		self.findCount.pack(side="left", padx=8)
		ttk.Button(self.findTools, text="↑", style="Tool.TButton", cursor="hand2", command=lambda: self.findInChat(-1)).pack(side="left")
		ttk.Button(self.findTools, text="↓", style="Tool.TButton", cursor="hand2", command=lambda: self.findInChat(1)).pack(side="left", padx=4)
		self.findQuery: str = ""
		self.findIndex: int = 0
		# Text widgets that carry find highlights now, so the next search can clear them.
		self.findAreas: list[tk.Text] = []
		self.findEntry.bind("<KeyRelease>", lambda event: self.findInChat(0))
		self.findEntry.bind("<Return>", lambda event: self.findInChat(1))
		self.findEntry.bind("<Shift-Return>", lambda event: self.findInChat(-1))
		self.findEntry.bind("<Escape>", self.hideFind)
		for shortcut in ("<Control-f>", "<Control-F>"):
			self.root.bind(shortcut, self.showFind)
		self.view: tk.Text = tk.Text(viewFrame, wrap="word", font=(UI_FONT, 11), width=1, height=1, bg=WORKSPACE, fg=TEXT, selectbackground="#344764", inactiveselectbackground="#344764", padx=28, pady=8, spacing2=4, borderwidth=0, state="disabled", cursor="arrow")
		self.transcriptScroll: ttk.Scrollbar = ttk.Scrollbar(viewFrame, command=self.view.yview)
		self.view.configure(yscrollcommand=self.transcriptScroll.set)
		self.view.pack(side="left", fill="both", expand=True)
		self.imageLinks: dict[str, str] = {}
		# Image name to video path, for the first frames of generated videos.
		self.videoLinks: dict[str, str] = {}
		# Saved file behind a generated image or video, for "Open folder".
		self.fileLinks: dict[str, str] = {}

		self.selectedBodies: set[tk.Text] = set()

		def highlightSelection(event: tk.Event) -> None:
			selected: set[tk.Text] = set()
			if self.view.tag_ranges("sel"):
				for _, name, _ in self.view.dump("sel.first", "sel.last", window=True):
					body: tk.Text = self.view.nametowidget(name).winfo_children()[0]
					selected.add(body)
			for body in self.selectedBodies - selected:
				if body.winfo_exists():
					body.tag_remove("transcriptSelection", "1.0", "end")
			for body in selected - self.selectedBodies:
				body.tag_add("transcriptSelection", "1.0", "end-1c")
			self.selectedBodies = selected

		def copySelection(event: tk.Event) -> str:
			if not self.view.tag_ranges("sel"):
				return "break"

			# Tk omits embedded windows from Text.get and the default clipboard handler.
			parts: list[str] = []
			for kind, value, _ in self.view.dump("sel.first", "sel.last", text=True, window=True):
				if kind == "window":
					body: tk.Text = self.view.nametowidget(value).winfo_children()[0]
					value = body.get("1.0", "end-1c")
				parts.append(value)
			if parts:
				self.view.clipboard_clear()
				self.view.clipboard_append("".join(parts))
			return "break"

		self.view.bind("<<Selection>>", highlightSelection)
		self.view.bind("<<Copy>>", copySelection)
		self.view.bind("<Button-3>", self.linkMenu)

		def openThumbnail(event: tk.Event) -> str:
			index: str = self.view.index(f"@{event.x},{event.y}")
			for _, name, _ in self.view.dump(index, index + "+1c", image=True):
				if event.num == 3:
					return self.imageMenu(event, self.imageLinks[name], self.fileLinks.get(name, ""))
				if name in self.videoLinks:
					from ui.video import Player
					Player(self.view.winfo_toplevel(), Path(self.videoLinks[name]))
				else:
					self.openImage(self.imageLinks[name])
			return "break"

		self.view.tag_bind("thumbnail", "<Button-1>", openThumbnail)
		self.view.tag_bind("thumbnail", "<Button-3>", openThumbnail)
		self.view.tag_bind("thumbnail", "<Enter>", lambda event: self.view.configure(cursor="hand2"))
		self.view.tag_bind("thumbnail", "<Leave>", lambda event: self.view.configure(cursor="arrow"))
		self.view.bind("<Configure>", lambda event: self.resizeBubbles())
		self.bubbleFont: font.Font = font.Font(font=self.view.cget("font"))
		self.view.tag_configure("user", justify="left", spacing1=4, spacing3=4)
		self.view.tag_configure("assistant", lmargin1=10, lmargin2=10)
		self.view.tag_configure("diffHead", foreground="#9bb8de", font=(UI_FONT, 9, "bold"), lmargin1=20, lmargin2=20, spacing1=6)
		for name, color in (("diffAdd", "#98d9b3"), ("diffRemove", "#ffa8a8"), ("diffPlain", "#8a8f98")):
			self.view.tag_configure(name, foreground=color, font=(MONO_FONT, 9), background="#17171d", lmargin1=24, lmargin2=24)
		self.view.tag_configure("thinking", foreground="#8a8f98", font=(UI_FONT, 9, "italic"), lmargin1=20, lmargin2=20)
		self.view.tag_configure("activityRow", foreground="#9bb8de", font=(UI_FONT, 9), spacing1=3, spacing3=5)
		dotFont: font.Font = font.Font(root=self.view, font=(UI_FONT, 9))
		self.dotSize: tuple[int, int] = (dotFont.measure("● ● ● "), dotFont.metrics("linespace"))
		self.dotImage = ImageTk.PhotoImage(Image.new("RGBA", self.dotSize), master=self.view)
		self.dotTrick: str = "wave"
		self.drawThinkingDots(0)
		# The model's update_plan checklist: done steps fade, the step in progress is bold.
		self.view.tag_configure("planDone", foreground="#7d828b", font=(UI_FONT, 10), lmargin1=20, lmargin2=38, spacing1=2, spacing3=2)
		self.view.tag_configure("planActive", foreground=TEXT, font=(UI_FONT, 10, "bold"), lmargin1=20, lmargin2=38, spacing1=2, spacing3=2)
		self.view.tag_configure("planTodo", foreground=TEXT, font=(UI_FONT, 10), lmargin1=20, lmargin2=38, spacing1=2, spacing3=2)
		self.view.tag_bind("activityRow", "<Enter>", lambda event: self.view.configure(cursor="hand2"))
		self.view.tag_bind("activityRow", "<Leave>", lambda event: self.view.configure(cursor="arrow"))
		self.view.tag_bind("activityRow", "<Button-1>", self.toggleActivity)
		self.view.tag_configure("stats", foreground="#8a8f98", font=(UI_FONT, 8))
		self.view.tag_configure("replyAction", foreground="#8a8f98", font=(UI_FONT, 8), spacing1=2, spacing3=8)
		# The icons under a reply come from the icon font Windows ships; without it the row shows words.
		if ICON_FONT in font.families(self.root):
			self.view.tag_configure("replyIcon", font=(ICON_FONT, 10))
		self.view.tag_configure("code", font=(MONO_FONT, 10), background="#17171d", lmargin1=24, lmargin2=24)
		self.view.tag_configure("inlinecode", font=(MONO_FONT, 10), background="#282833")
		self.view.tag_configure("bold", font=(UI_FONT, 11, "bold"))
		self.view.tag_configure("heading", font=(UI_FONT, 13, "bold"), spacing1=6)
		# Formatting tags win over the role tags.
		for tag in ("code", "inlinecode", "bold", "heading", "thinking", "stats"):
			self.view.tag_raise(tag)

		composer: tk.Canvas = tk.Canvas(main, height=134, bg=WORKSPACE, highlightthickness=0)
		# The composer floats over the bottom of the transcript, which runs the full height behind it and shows on both sides.
		composer.place(in_=viewFrame, relx=0.5, rely=1.0, anchor="s", y=-24, width=784)
		viewFrame.bind("<Configure>", lambda event: composer.place_configure(width=max(1, min(784, event.width - 44))), add="+")
		# Empty space under the last line, as tall as the composer, so the end of the chat scrolls clear of it.
		self.view.tag_configure("tail")

		def padTail(event: tk.Event) -> None:
			if not self.view.edit_modified():
				return
			# Spacing counts only from a line's first character, so the tag covers the whole last line and nothing above it.
			self.view.tag_remove("tail", "1.0", "end")
			self.view.tag_add("tail", "end-1c linestart", "end")
			self.view.edit_modified(False)

		self.view.bind("<<Modified>>", padTail)
		composer.bind("<Configure>", lambda event: self.view.tag_configure("tail", spacing3=event.height + 30), add="+")
		context: tk.Frame = tk.Frame(composer, bg="#101014")
		contextBox: int = composer.create_window(0, 24, window=context, height=26)
		self.folderButton: tk.Button = tk.Button(context, command=lambda: self.editProject(self.folderProject), bg="#101014", fg=MUTED, disabledforeground=MUTED, activebackground=PANEL, activeforeground=TEXT, font=(UI_FONT, 9), bd=0, highlightthickness=0, anchor="e", padx=3, pady=2)
		self.folderButton.pack(side="left")
		self.permissionButton: ttk.Button = ttk.Button(context, text="Ask first ▾", style="Tool.TButton", cursor="hand2", command=self.togglePermissions)
		self.permissionButton.pack(side="right")
		self.desktopButton: ttk.Button = ttk.Button(context, text="Desktop: Off", style="Tool.TButton", cursor="hand2", command=self.toggleDesktop)
		self.desktopButton.pack(side="right", padx=5)
		self.desktopButton.bind("<Button-3>", self.desktopOptions)
		self.commandBar: tk.Toplevel | None = None
		self.barKey: subprocess.Popen | None = None
		self.barBinding: tuple | None = None
		self.pausedChain: tuple | None = None
		try:
			self.bindBarKey(str(self.settings.get("bar_shortcut", "Space")))
		except ValueError:
			self.bindBarKey("Space")
		if not IS_WINDOWS:
			self.root.bind("<Control-Shift-F12>", lambda event: self.toggleDesktop() if self.desktop else None, add="+")
		self.goalButton: ttk.Button = ttk.Button(context, text="Goal: Off", style="Tool.TButton", cursor="hand2", command=self.toggleGoal)
		self.goalButton.pack(side="right", padx=3)
		# How full the local model's context is for the open chat; a click spells out the numbers.
		self.contextMeter: tk.Label = tk.Label(context, bg="#101014", fg=MUTED, font=(UI_FONT, 9), cursor="hand2")
		self.contextMeter.pack(side="right", padx=6)
		# Chats whose tokens are being counted or were counted this session, so each is asked once.
		self.contextCounting: set[str] = set()
		self.contextMeter.bind("<Button-1>", lambda event: self.showChatStatus(lang.tr("{0:,} of {1:,} tokens in context. Older messages are summarized at {2}%, or now with /compact.").format(self.current.get('context', 0), self.contextSize, self.settings['compact_at']), transient=True))
		self.chatTitle: tk.Label = tk.Label(context, bg="#101014", fg=MUTED, font=(UI_FONT, 9), anchor="w")
		self.chatTitle.pack(side="left", padx=16)
		self.projectArrow: tk.PhotoImage = tk.PhotoImage(width=14, height=6)
		for row in range(4):
			self.projectArrow.put(MUTED, to=(6 + row, row + 1, 13 - row, row + 2))

		def pickProject(event: tk.Event) -> str:
			if self.current["messages"] or self.chatBusy or self.pendingSend:
				return "break"
			destinations: list[str] = [*self.projects, ""]
			choice: int | None = self.popup(self.chatTitle.winfo_rootx(), self.chatTitle.winfo_rooty(), [name or "Ungrouped" for name in destinations], destinations.index(self.draftProject))
			if choice is not None:
				row: str = "group:" + destinations[choice]
				self.chatList.selection_set(row)
				self.chatList.focus(row)
				self.chatList.see(row)
			self.input.focus_set()
			return "break"

		for trigger in ("<ButtonRelease-1>", "<Return>", "<space>", "<Down>"):
			self.chatTitle.bind(trigger, pickProject)

		inputFrame: tk.Frame = tk.Frame(composer, bg=PANEL)
		box: int = composer.create_window(0, 86, window=inputFrame, height=72)

		self.composer: tk.Canvas = composer
		self.previews: tk.Canvas = tk.Canvas(inputFrame, height=68, width=1, bg=PANEL, highlightthickness=0, xscrollincrement=12)
		self.previewScroll: ttk.Scrollbar = ttk.Scrollbar(inputFrame, orient="horizontal", command=self.previews.xview)
		self.previews.configure(xscrollcommand=self.previewScroll.set)
		# Messages queued while a reply runs, one row each, above everything else in the composer.
		self.queueFrame: tk.Frame = tk.Frame(inputFrame, bg=PANEL)

		def layoutComposer(event: tk.Event) -> None:
			if self.welcome.winfo_manager() == "place":
				self.welcome.place_configure(y=-(event.height + 24) // 2)
			width: int = min(780, event.width - 4)
			left: int = (event.width - width) // 2
			right: int = left + width
			extra: int = event.height - 134
			composer.itemconfigure(box, height=72 + extra)
			composer.delete("outline")
			# Both panels are painted at four times the size and scaled down, which smooths the curves that canvas polygons draw stepped.
			skin: Image.Image = Image.new("RGB", (event.width * 4, event.height * 4), WORKSPACE)
			pen: ImageDraw.ImageDraw = ImageDraw.Draw(skin)
			pen.rounded_rectangle((left * 4, 8, right * 4, (132 + extra) * 4), 104, "#101014", "#24242a", 4)
			pen.rounded_rectangle(((left + 5) * 4, 172, (right - 5) * 4, (127 + extra) * 4), 80, PANEL, "#38383f", 4)
			# Tk shows an image only while Python holds a reference to it.
			self.composerSkin: ImageTk.PhotoImage = ImageTk.PhotoImage(skin.reduce(4))
			composer.create_image(0, 0, image=self.composerSkin, anchor="nw", tags="outline")
			for window, y in ((contextBox, 24), (box, 86 + extra / 2)):
				composer.coords(window, event.width // 2, y)
				composer.itemconfigure(window, width=max(1, width - 38))
			if IS_WINDOWS:
				# Cut the canvas window itself to the panel's rounded shape, so the transcript shows through the corners. The system owns the region once set.
				# ponytail: Windows only; elsewhere the corners stay square in the background colour.
				ctypes.windll.user32.SetWindowRgn(composer.winfo_id(), ctypes.windll.gdi32.CreateRoundRectRgn(left - 1, 1, right + 2, event.height, 50, 50), True)

		composer.bind("<Configure>", layoutComposer, add="+")
		self.input: tk.Text = tk.Text(inputFrame, height=2, width=1, wrap="word", font=(UI_FONT, 11), bg=PANEL, fg=TEXT, insertbackground=TEXT, selectbackground="#364963", bd=0, padx=4, pady=5)
		self.input.pack(fill="both", expand=True)
		self.input.bind("<Return>", self.onEnter)
		# Ahead of the Text class binding, where Ctrl+F moves the caret.
		self.input.bind("<Control-f>", self.showFind)
		self.input.bind("<<Paste>>", self.pasteImage)
		self.input.bind("<<Paste>>", lambda event: self.input.after_idle(lambda: (self.fitComposer(), self.input.see("insert"))), add="+")
		self.pendingDocuments: list[dict] = []
		self.readingDrop: bool = False
		self.input.bind("<Configure>", lambda event: self.layoutAttachments() if self.pendingImages or self.pendingDocuments else self.fitComposer())
		hint: tk.Label = tk.Label(self.input, text="Ask anything, or attach an image", font=self.input.cget("font"), bg=PANEL, fg=MUTED, bd=0, highlightthickness=0, padx=0, pady=0)
		hint.place(x=3, y=0)
		self.inputHint: tk.Label = hint
		self.suggestion: str = ""
		self.historyIndex: int | None = None
		self.historyDraft: str = ""

		def acceptSuggestion(event: tk.Event) -> str | None:
			if event.state & SHORTCUT_MODIFIERS:
				return None
			if event.widget is not self.input:
				if event.widget not in (self.chatList, self.view, self.root) or not self.inputHint.winfo_viewable():
					return None
				if event.widget is self.chatList and not self.chatList.focus().startswith("chat:"):
					return None
				if not self.suggestion or not self.input.compare("end-1c", "==", "1.0"):
					return None
			self.input.focus_set()
			if self.suggestion and self.input.compare("end-1c", "==", "1.0"):
				self.input.insert("1.0", self.suggestion)
				return "break"
			return None

		def preventEmptySelection(event: tk.Event) -> str | None:
			# Tk selects its trailing newline even when the text widget is empty.
			if event.widget.compare("end-1c", "==", "1.0"):
				self.input.focus_set()
				return "break"
			return None

		for widget in (self.input, self.view):
			widget.bind("<Double-Button-1>", preventEmptySelection)
			widget.bind("<Triple-Button-1>", preventEmptySelection)
		hint.bind("<Button-1>", lambda event: self.input.focus_set())
		self.input.bind("<Tab>", acceptSuggestion)
		self.input.bind("<Right>", acceptSuggestion)
		self.root.bind("<Right>", acceptSuggestion, add="+")
		self.input.bind("<Up>", self.browseHistory)
		self.input.bind("<Down>", self.browseHistory)

		def updateHint(event: tk.Event) -> None:
			if self.input.compare("end-1c", "==", "1.0"):
				hint.place(x=3, y=0)
			else:
				hint.place_forget()
			self.input.edit_modified(False)
			self.fitComposer()

		self.input.bind("<<Modified>>", updateHint)
		side: tk.Frame = tk.Frame(inputFrame, bg=PANEL)
		side.pack(side="bottom", fill="x", before=self.input)
		self.sendButton: tk.Canvas = tk.Canvas(side, width=30, height=30, bg=PANEL, highlightthickness=0, cursor="hand2", takefocus=True)
		self.sendButton.pack(side="right")
		self.actionImages: dict[tuple[bool, bool], ImageTk.PhotoImage] = {}
		for busy in (False, True):
			for highlighted in (False, True):
				button: Image.Image = Image.new("RGBA", (120, 120))
				draw: ImageDraw.ImageDraw = ImageDraw.Draw(button)
				draw.ellipse((4, 4, 115, 115), fill="#b7d4ff" if highlighted else TEXT)
				if busy:
					draw.rounded_rectangle((40, 40, 79, 79), radius=6, fill=WORKSPACE)
				else:
					draw.line([(38, 57), (60, 35), (82, 57)], fill=WORKSPACE, width=8, joint="curve")
					draw.line((60, 36, 60, 85), fill=WORKSPACE, width=8)

				self.actionImages[busy, highlighted] = ImageTk.PhotoImage(button.resize((30, 30), Image.Resampling.LANCZOS))

		self.actionHighlighted: bool = False
		self.sendButton.create_image(15, 15, image=self.actionImages[False, False], tags="action")
		for trigger in ("<Enter>", "<FocusIn>"):
			self.sendButton.bind(trigger, lambda event: self.drawAction(True))
		for trigger in ("<Leave>", "<FocusOut>"):
			self.sendButton.bind(trigger, lambda event: self.drawAction(False))
		for trigger in ("<Button-1>", "<Return>", "<space>"):
			self.sendButton.bind(trigger, lambda event: self.stopGenerating() if self.chatBusy or self.pendingSend else self.send())
		# The second press of a double-click lands here, not on <Button-1>, so it cannot stop the reply it just sent.
		self.sendButton.bind("<Double-Button-1>", lambda event: "break")
		ttk.Checkbutton(side, text="Thinking", style="Tool.TCheckbutton", cursor="hand2", variable=self.showThinking, command=self.onToggleThinking).pack(side="right", padx=8)
		ttk.Style(side).configure("Attach.Tool.TButton", font=(UI_FONT, 13), padding=(6, 1))
		attach: ttk.Button = ttk.Button(side, text="+", style="Attach.Tool.TButton", cursor="hand2", command=self.attachImage)
		attach.pack(side="left")
		# Voice input records with the platform's own tools and transcribes with the optional faster-whisper package.
		self.recorder: voice.Recorder | None = None
		self.transcribing: bool = False
		self.liveConversation: live_voice.Conversation | None = None
		self.talkDraft: tuple | None = None
		self.sharing: threading.Event | None = None
		self.liveView: _live.View | None = None
		self.talkPending: tuple | None = None
		self.talkMuted: bool = False
		self.interruptSpeech: bool = False
		self.speechOffset: int = 0
		self.speechTail: str = ""
		self.talkTurn: voice.VoiceTurn | None = None
		self.talkTimer: str | None = None
		self.downloadBusy: bool = False
		self.downloadOpen: tk.Toplevel | None = None
		self.downloadFinish: Callable[[bool], None] | None = None
		self.downloadDone: str = ""
		tipButtons: list[ttk.Button] = [attach]
		if voice.available():
			self.micImages: dict[bool, ImageTk.PhotoImage] = {}
			for listening in (False, True):
				color: str = "#b7d4ff" if listening else TEXT
				mic: Image.Image = Image.new("RGBA", (120, 120))
				draw = ImageDraw.Draw(mic)
				draw.rounded_rectangle((44, 10, 76, 70), radius=16, fill=color)
				draw.arc((28, 34, 92, 90), start=0, end=180, fill=color, width=8)
				draw.line((60, 90, 60, 108), fill=color, width=8)
				draw.line((42, 108, 78, 108), fill=color, width=8)
				self.micImages[listening] = ImageTk.PhotoImage(mic.resize((18, 18), Image.Resampling.LANCZOS))
			self.micButton: ttk.Button = ttk.Button(side, image=self.micImages[False], style="Attach.Tool.TButton", cursor="hand2", command=self.startDictation)
			self.micButton.pack(side="left")
			tipButtons.append(self.micButton)

		self.talkImages: dict[bool, ImageTk.PhotoImage] = {}
		for active in (False, True):
			color = "#b7d4ff" if active else TEXT
			speaker: Image.Image = Image.new("RGBA", (120, 120))
			draw = ImageDraw.Draw(speaker)
			draw.polygon([(6, 41), (27, 41), (58, 15), (58, 105), (27, 79), (6, 79)], fill=color)
			draw.arc((17, 26, 85, 94), start=-48, end=48, fill=color, width=10)
			draw.arc((-9, 0, 111, 120), start=-51, end=51, fill=color, width=10)
			self.talkImages[active] = ImageTk.PhotoImage(speaker.resize((18, 18), Image.Resampling.LANCZOS))

		self.talkButton: ttk.Button = ttk.Button(side, image=self.talkImages[False], style="Attach.Tool.TButton", cursor="hand2", command=self.toggleTalk)
		self.talkButton.pack(side="left")
		languages: list[str] = ["Automatic", "English", "Greek", "Spanish", "German", "French", "Chinese", "Arabic", "Swahili"]
		self.commandLanguage: str | None = self.settings.get("command_language")
		if self.commandLanguage not in voice.LANGUAGES:
			self.commandLanguage = None
		self.replyLanguage: str = self.settings.get("reply_language", "")
		if self.replyLanguage not in languages[1:]:
			self.replyLanguage = ""
		self.sendingVoice: bool = False
		self.testingInput: bool = False
		def interruptMode(event: tk.Event) -> None:
			choice: int | None = self.popup(event.x_root, event.y_root, ["Wait for spoken replies", "Interrupt by speaking (headphones only)", "Recognition language", "Reply language", "Start Gemini Live (cloud)", "Start OpenAI Realtime (cloud)", "Start OpenRouter Live (cloud)"], int(self.interruptSpeech))
			if choice in (4, 5, 6):
				provider: str = tuple(live_voice.KEYS)[choice - 4]
				credential: str = live_voice.KEYS[provider]
				if self.talkDraft is not None or self.testingInput or self.recorder or self.transcribing or self.chatBusy or self.pendingSend or not self.current or voice.speaking():
					self.showChatStatus("Stop voice chat and pending work before starting live voice.", transient=True)
					return
				if not os.environ.get(credential):
					self.prompt(provider, f"Set {credential} before launching Daedalus to use this optional cloud mode.")
					return
				if not self.prompt(f"Start {provider}?", f"{provider} and its upstream provider receive continuous microphone audio until you stop with the speaker or Escape. Audio can reconnect twice. API charges can apply. Use headphones. Screen sharing requires separate approval.", "Start"):
					return
				grant = self.desktop
				if grant and (self.planning or not self.prompt("Allow desktop requests?", f"{provider} can propose one desktop command at a time under your active Desktop grant. Each needs manual approval. Only a status goes back to the service. Cancel for voice only.", "Allow requests")):
					grant = None
				if self.chatBusy or self.closing or not self.current or (grant and (self.desktop is not grant or grant.revoked.is_set())):
					return
				self.liveConversation = live_voice.Conversation(self.replyLanguage, provider, grant)
				self.talkDraft = self.sendDraft()
				self.talkMuted = False
				self.talkButton.configure(image=self.talkImages[True])
				self.viewButton.configure(text="Live · Screen off")
				threading.Thread(target=self.liveConversation.run, daemon=True).start()
				self.pollTalk()
				return
			if choice in (2, 3):
				codes: list[str | None] = [None, *voice.LANGUAGES]
				selected: int = codes.index(self.commandLanguage) if choice == 2 else languages.index(self.replyLanguage or "Automatic")
				index: int | None = self.popup(event.x_root, event.y_root, languages, selected)
				if index is None:
					return
				if choice == 2:
					self.commandLanguage = codes[index]
					self.storeControl("command_language", self.commandLanguage)
					if self.talkTurn:
						self.talkTurn.stop.set()
						self.talkTurn = None
					if self.liveView:
						self.liveView.stop.set()
						self.liveView = None
				else:
					self.replyLanguage = languages[index] if index else ""
					self.storeControl("reply_language", self.replyLanguage)
			elif choice is not None:
				self.interruptSpeech = choice == 1
				if self.talkTurn:
					self.talkTurn.interrupt = self.interruptSpeech
		self.talkButton.bind("<Button-3>", interruptMode)
		self.viewButton: ttk.Button = ttk.Button(side, text="Screen off", style="Tool.TButton", command=self.toggleView)
		self.viewButton.pack(side="left")
		tipButtons.append(self.talkButton)
		self.root.bind("<Escape>", lambda event: self.stopTalk(), add="+")
		tip: tk.Toplevel | None = None
		timer: str | None = None

		def showTip(button: ttk.Button) -> None:
			nonlocal tip, timer
			timer = None
			if not button.winfo_viewable() or tip is not None:
				return
			if button is attach:
				label: str = "Attach images"
			elif button is self.talkButton:
				label = "Start hands-free voice chat. Right-click for languages and interruption settings."
				if self.talkDraft is not None:
					label = "Stop listening and speaking (Esc)"
					if self.liveConversation:
						label = self.liveConversation.status + ". " + label
					elif self.talkTurn:
						label = self.talkTurn.status + ". " + label
			else:
				label = "Stop dictation and add text to the draft" if self.recorder else "Dictate a draft to review before sending"

			tip = tk.Toplevel(button, bg=EDGE)
			tip.withdraw()
			tip.overrideredirect(True)
			tip.transient(self.root)
			tk.Label(tip, text=label, bg="#27272e", fg=TEXT, font=(UI_FONT, 9), padx=9, pady=5).pack(padx=1, pady=1)
			tip.update_idletasks()
			tip.geometry(f"+{button.winfo_rootx()}+{button.winfo_rooty() - tip.winfo_reqheight() - 6}")
			tip.deiconify()

		def toggleTip(event: tk.Event) -> None:
			nonlocal timer, tip
			if timer is not None:
				attach.after_cancel(timer)
				timer = None
			if tip is not None:
				tip.destroy()
				tip = None
			if event.type == tk.EventType.Enter:
				timer = attach.after(400, showTip, event.widget)

		for button in tipButtons:
			for trigger in ("<Enter>", "<Leave>", "<ButtonPress>", "<Unmap>", "<KeyPress>"):
				button.bind(trigger, toggleTip)
		self.modelDisplay: tk.StringVar = tk.StringVar(value=self.modelLabel(self.chatModel.get()) + "  ▾")
		self.chatModel.trace_add("write", self.refreshModelLabel)
		self.modelFile.trace_add("write", self.refreshModelLabel)
		self.modelPicker: ttk.Button = ttk.Button(side, textvariable=self.modelDisplay, style="Model.TButton", cursor="hand2", command=self.pickModel)
		self.modelPicker.pack(side="right")
		self.modelPicker.bind("<Down>", lambda event: self.modelPicker.invoke())
		self.statusTimer: str | None = None
		self.chatStatus: tk.Label = tk.Label(main, text="", height=1, bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9))
		# Floats under the composer and is only as wide as its text, so the transcript shows around it and it vanishes when empty.
		self.chatStatus.place(in_=viewFrame, relx=0.5, rely=1.0, anchor="s", y=-3)
		# Shown only while something downloads.
		self.chatProgress: ttk.Progressbar = ttk.Progressbar(main, maximum=1000)
		try:
			from tkinterdnd2 import TkinterDnD, DND_FILES
			TkinterDnD.require(self.root)
			for target in (main, self.view, self.welcome, composer, self.input, hint, self.previews):
				target.drop_target_register(DND_FILES)
				target.dnd_bind("<<Drop>>", self.dropFiles)
				target.dnd_bind("<<DropPosition>>", lambda event: "copy")
		except (ImportError, RuntimeError, tk.TclError):
			self.showChatStatus("File drops unavailable. Install the dependencies from tools/requirements.txt.")

	def pickModel(self) -> None:
		models: list[str] = [LOCAL_MODEL] + cliModels(self.settings["cli_models"]) + apiModels(self.settings)
		current: str = self.chatModel.get()
		index: int | None = self.popup(self.modelPicker.winfo_rootx(), self.modelPicker.winfo_rooty(), [self.modelLabel(model) for model in models], models.index(current) if current in models else 0)
		if index is not None:
			self.chatModel.set(models[index])
			self.saveFromUi()

	def onToggleThinking(self) -> None:
		self.saveFromUi()
		self.renderConversation()

	def suggestReply(self) -> None:
		self.suggestion = ""
		messages: list[dict] = self.current["messages"]
		if not self.chatBusy:
			if self.pendingDocuments:
				self.suggestion = "Summarize the attached files."
			elif self.pendingImages:
				self.suggestion = "What stands out in these images?"
				if len(self.pendingImages) == 1:
					self.suggestion = "What stands out in this image?"
			elif messages and messages[-1]["role"] == "assistant":
				reply: dict = messages[-1]
				stats: str = reply.get("stats", "").lower()
				content: str = reply["content"].lower()
				if "tool limit" in stats or stats == "stopped":
					self.suggestion = "Check what finished and continue where you left off."
				elif stats.startswith("error:"):
					command: str = _plugin_turn.direct(messages[-2]["content"]) if len(messages) > 1 and messages[-2]["role"] == "user" else ""
					self.suggestion = "/plugin " + command if command.startswith("install ") else "Explain the error and suggest a fix."
				elif "installed " in content and "plugin" in content:
					self.suggestion = "/plugins"
				elif self.planning:
					self.suggestion = "Carry out the plan."
				elif "suggestion" in reply:
					# Written by the local model after the reply; empty while it writes and when it saw nothing worth asking. The rules below stand in when no local model runs or its call failed.
					self.suggestion = reply["suggestion"]
				elif any(action.startswith(("edit_file", "create_file", "apply_patch", "apply_diff", "replace_in_files")) for action in reply.get("actions", [])):
					self.suggestion = "Review the changes and run the relevant tests."
				elif "test" in content and "failed" in content:
					self.suggestion = "Investigate the failing tests and explain the cause."
				elif "```" in content:
					self.suggestion = "Show me how to test this code."
				elif content.strip():
					self.suggestion = "Show me a concrete example."

		self.inputHint.configure(text=self.suggestion or "Ask anything, or attach an image", cursor="xterm")

	def refreshWorkingFolder(self) -> None:
		project: str = self.draftProject or self.chatPath(self.current["id"]).parent.name
		self.folderProject = project
		editable: bool = project in self.projects and not self.chatBusy and not self.pendingSend
		try:
			folder: str = self.projectFolder(project) or "No folder"
		except (OSError, ValueError, KeyError, TypeError):
			folder = "Folder unavailable"
		if len(folder) > 32:
			folder = folder[:6] + "\u2026" + folder[-24:]
		self.folderButton.configure(text=folder, state="normal" if editable else "disabled", cursor="hand2" if editable else "")

	def showContext(self) -> None:
		"""Context meter: the share of the local model's context the open chat fills, amber once compaction is due. Blank when unknown or for a cloud model."""
		if not self.current or not self.contextSize or self.chatModel.get() != LOCAL_MODEL:
			self.contextMeter.config(text="")
			return
		conversation: dict = self.current
		used: int | None = conversation.get("context")
		if used is None:
			self.contextMeter.config(text="")
			# A chat with no count yet (new, or last answered before the meter existed) is counted off the UI thread; the result comes back as a chat_context event.
			if conversation["id"] not in self.contextCounting:
				self.contextCounting.add(conversation["id"])
				systemPrompt: str = self.systemPrompt.get()

				def count() -> None:
					try:
						self.events.put(("chat_context", (conversation["id"], chatTokens(apiMessages(conversation, systemPrompt)))))
					except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
						# Server not up yet: the next redraw asks again.
						self.contextCounting.discard(conversation["id"])

				threading.Thread(target=count, daemon=True).start()
			return
		percent: int = min(100, used * 100 // self.contextSize)
		self.contextMeter.config(text=lang.tr("Context {0}%").format(percent), fg="#e0b060" if 0 < self.settings["compact_at"] <= percent else MUTED)

	def renderConversation(self) -> None:
		self.showContext()
		self.refreshWorkingFolder()
		self.showQueue()
		self.suggestReply()
		title: str = self.current["title"] if self.current["messages"] else "Ungrouped"
		draft: bool = not self.current["messages"]
		self.chatTitle.config(text=self.draftProject or title, image=self.projectArrow if draft else "", compound="right", cursor="hand2" if draft else "", takefocus=draft)
		# A redraw draws the running reply whole; its next words start a new live stretch.
		self.formatLive(True)
		self.view.configure(state="normal")
		self.view.delete("1.0", "end")
		self.activityMessages: list[dict] = []
		self.planMessages: list[dict] = []
		self.imageLinks.clear()
		self.videoLinks.clear()
		self.fileLinks.clear()
		self.capturePhotos: list[ImageTk.PhotoImage] = []
		self.thumbnails = {url: self.thumbnails[url] for message in self.current["messages"] for url in message.get("images", []) if url in self.thumbnails}
		if not self.current["messages"]:
			self.findBar.place_forget()
			if self.findTools.winfo_manager():
				self.hideFind()
			self.transcriptScroll.pack_forget()
			self.welcome.place(relx=0.5, rely=0.5, y=-(self.composer.winfo_reqheight() + 24) // 2, anchor="center")
			self.welcome.lift()
		else:
			self.welcome.place_forget()
			self.findBar.place(relx=1.0, x=-26, y=6, anchor="ne")
			self.transcriptScroll.pack(side="right", fill="y", before=self.view)
		summary: dict | None = self.current.get("summary")
		for index, message in enumerate(self.current["messages"]):
			if summary and index == summary["upto"]:
				self.view.insert("end", lang.tr("\nThe model sees the messages above only as a summary now (the chat outgrew its context).\n"), ("stats",))
			if index:
				self.view.insert("end", "\n", ())
			self.renderMessage(message)
		self.view.configure(state="disabled")
		self.view.see("end")

	def resizeBubbles(self, target: tk.Canvas | None = None) -> None:
		limit: int = max(64, min(780, int((self.view.winfo_width() - 60) * 0.76)))
		for bubble in [target] if target else self.view.winfo_children():
			width: int = min(limit, max(44, bubble.naturalWidth))
			if bubble.winfo_width() != width:
				bubble.configure(width=width)
			body: tk.Text = bubble.winfo_children()[0]
			body.place_configure(width=width - 32)
			if body.winfo_width() != width - 32:
				continue
			height: int = int(body.tk.call(body, "count", "-update", "-ypixels", "1.0", "end"))
			body.place_configure(height=height)
			bubble.configure(height=height + 20)
			bubble.delete("outline")
			color: str = body.cget("bg")
			roundedPanel(bubble, 1, 1, width - 1, height + 19, 19, color, color)

	def linkMenu(self, event: tk.Event) -> str | None:
		view: tk.Text = event.widget
		index: str = view.index(f"@{event.x},{event.y}")
		tags: tuple = view.tag_names(index)
		if "thumbnail" in tags:
			return None
		line: str = view.get(index + " linestart", index + " lineend")
		column: int = len(view.get(index + " linestart", index))
		target: str = ""
		for match in re.finditer(r"\[[^\]]+\]\(([^()]+(?:\([^()]*\)[^()]*)*)\)", line):
			if match.start() <= column < match.end():
				target = match[1].strip().strip("<>")
				break
		if not target and "inlinecode" in tags:
			start, end = view.tag_prevrange("inlinecode", index + "+1c")
			target = view.get(start, end)
		if not target:
			for match in re.finditer(r"""["']([a-z]:[\\/][^"']+)["']|(?:https?://|file:///|[a-z]:[\\/]|(?<!\w)/)[^\s<>"'`]+""", line, re.I):
				if match.start() <= column < match.end():
					target = (match[1] or match[0]).rstrip(".,;:!?]}")
					while target.endswith(")") and target.count(")") > target.count("("):
						target = target[:-1]
					break
		if not target:
			# Plain text: offer Copy for a selection, through the <<Copy>> handler that also copies message bubbles.
			# A bubble's own selection, else the transcript's, which spans bubbles.
			source: tk.Text = view if view.tag_ranges("sel") else self.view
			if source.tag_ranges("sel") and self.popup(event.x_root, event.y_root, ["Copy"]) == 0:
				source.event_generate("<<Copy>>")
			return "break"

		try:
			web: bool = target.lower().startswith(("https://", "http://"))
			if web:
				if not urlsplit(target).hostname or any(char.isspace() for char in target):
					return None
				labels: list[str] = ["Copy", "Open URL"]
			else:
				if target.lower().startswith("file:///"):
					target = unquote(urlsplit(target).path)
				if re.match(r"^/[a-zA-Z]:/", target):
					target = target[1:]
				if target.startswith(("\\", "//")) or "://" in target:
					return None
				path: Path = Path(target)
				if not path.is_absolute():
					folder: str = self.projectFolder(self.folderProject)
					if not folder or not (Path(folder) / path).exists():
						return None
					path = Path(folder) / path
				target = str(path)
				labels = ["Copy", "Open folder"]
				from tools.media._video import EXTENSIONS
				if path.suffix.lower() in EXTENSIONS:
					labels.append("Play video")

			action = self.popup(event.x_root, event.y_root, labels)
			if action == 0:
				view.clipboard_clear()
				view.clipboard_append(target)
			elif action == 2 and not web:
				from ui.video import Player
				Player(view.winfo_toplevel(), path)
			elif action == 1:
				if web:
					if not webbrowser.open(target):
						raise OSError("No browser available.")
				elif not path.exists():
					raise FileNotFoundError(target)
				elif IS_WINDOWS:
					subprocess.Popen(["explorer.exe", str(path)] if path.is_dir() else ["explorer.exe", "/select,", str(path)])
				else:
					subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])
		except (OSError, ValueError, tk.TclError) as error:
			self.showChatStatus(lang.tr("Cannot open link: {0}").format(error), transient=True)
		return "break"

	def renderCapture(self, url: str, video: str = "", file: str = "") -> None:
		if not isinstance(url, str) or not url.startswith("data:image/png;base64,"):
			return
		photo = attachmentPreview(url, bounds=(420, 360))
		if not photo:
			self.view.insert("end", lang.tr("[Screenshot unavailable]\n"), ("stats",))
			return
		self.capturePhotos.append(photo)
		name: str = self.view.image_create("end", image=photo, padx=10, pady=8)
		self.imageLinks[name] = url
		if video:
			self.videoLinks[name] = video
		if file or video:
			self.fileLinks[name] = file or video
		self.view.tag_add("thumbnail", name)
		self.view.tag_add("assistant", name)
		self.view.insert("end", "\n", ("assistant",))

	def renderMessage(self, message: dict) -> None:
		if message["role"] == "user":
			for document in message.get("documents", []):
				self.view.insert("end", document["name"] + "\n", ("user", "inlinecode"))
			if message.get("images"):
				for url in message["images"]:
					if url not in self.thumbnails:
						self.thumbnails[url] = attachmentPreview(url)
					photo = self.thumbnails[url]
					if photo:
						name: str = self.view.image_create("end", image=photo, padx=4, pady=5)
						self.imageLinks[name] = url
						self.view.tag_add("thumbnail", name)
						self.view.tag_add("user", name)
					else:
						self.view.insert("end", lang.tr("[Preview unavailable]"), ("stats",))
					self.view.insert("end", " ")
				self.view.insert("end", "\n")
			content: str = message["content"]
			if content:
				color: str = "#2d2d30"
				bubble: tk.Canvas = tk.Canvas(self.view, bg=WORKSPACE, highlightthickness=0, bd=0, height=40)
				body: tk.Text = tk.Text(bubble, font=self.bubbleFont, wrap="word", bg=color, fg=TEXT, selectbackground="#435876", bd=0, highlightthickness=0, padx=0, pady=0, spacing2=3, cursor="xterm", takefocus=False)
				def selectTranscript(event: tk.Event) -> str:
					self.view.focus_set()
					self.view.tag_add("sel", "1.0", "end-1c")
					return "break"

				def dragOut(event: tk.Event) -> str | None:
					"""A drag that leaves the bubble selects in the transcript from this message to the pointer, so one selection spans messages."""
					if 0 <= event.x < body.winfo_width() and 0 <= event.y < body.winfo_height():
						return None
					anchor: str = self.view.index(str(bubble))
					pointer: str = self.view.index(f"@{event.x_root - self.view.winfo_rootx()},{event.y_root - self.view.winfo_rooty()}")
					body.tag_remove("sel", "1.0", "end")
					self.view.focus_set()
					self.view.tag_remove("sel", "1.0", "end")
					if self.view.compare(pointer, ">", anchor):
						self.view.tag_add("sel", anchor, pointer)
					else:
						self.view.tag_add("sel", pointer, anchor + "+1c")
					return "break"

				body.bind("<B1-Motion>", dragOut)
				body.bind("<<SelectAll>>", selectTranscript)
				body.bind("<Button-3>", self.linkMenu)
				body.bind("<Control-a>", selectTranscript)
				for tag in ("bold", "heading", "inlinecode", "code"):
					body.tag_configure(tag, font=self.view.tag_cget(tag, "font"))
				body.tag_configure("inlinecode", background=PANEL)
				body.tag_configure("transcriptSelection", background=self.view.cget("selectbackground"))
				insertMarkdown(body, content, "body")
				body.delete("end-2c", "end-1c")
				body.configure(state="disabled")
				body.place(x=16, y=10, width=1, height=1)
				bubble.naturalWidth = max(self.bubbleFont.measure(line) for line in content.split("\n")) + 35
				body.bind("<Configure>", lambda event: self.resizeBubbles(event.widget.master))
				for widget in (body, bubble):
					widget.bind("<MouseWheel>", lambda event: self.view.event_generate("<MouseWheel>", delta=event.delta) or "break")
					if not IS_WINDOWS:
						widget.bind("<Button-4>", lambda event: self.view.yview_scroll(-3, "units") or "break")
						widget.bind("<Button-5>", lambda event: self.view.yview_scroll(3, "units") or "break")
				self.view.window_create("end", window=bubble)
				self.view.tag_add("user", "end-2c")
				self.view.insert("end", "\n", ("user",))
				self.resizeBubbles(bubble)
				# A request left without a reply, after a restart or a failed start, can be sent again.
				if message is self.current["messages"][-1] and not self.chatBusy:
					self.replyActions(message)
			return
		live: bool = self.chatBusy and message is self.busyChat["messages"][-1]
		grouped: bool = live or bool(message.get("actions")) or bool(self.showThinking.get() and message.get("reasoning"))
		if message.get("plan"):
			self.showPlan(message)
		if grouped:
			self.activityMessages.append(message)
			self.activityHeader(len(self.activityMessages) - 1, False)
		for changed in message.get("diffs", []):
			self.renderDiff(changed)
		insertMarkdown(self.view, message["content"].strip(), "assistant", self.replyImage)
		previousCapture: str = ""
		for index, url in enumerate(message.get("captures", [])):
			if url != previousCapture:
				self.renderCapture(url, message.get("videos", {}).get(str(index), ""), message.get("files", {}).get(str(index), ""))
				previousCapture = url
		if message.get("stats") and (not grouped or message["stats"].lower().startswith(("error", "stopped"))):
			self.view.insert("end", lang.stats(message["stats"]) + "\n", ("stats",))
		if not live:
			self.replyActions(message)

	def replyActions(self, message: dict) -> None:
		"""The small row of icons under a message: Copy and Fork for a reply with text, and Regenerate under the last message of the chat."""
		mine: bool = message["role"] == "user"
		icons: bool = "replyIcon" in self.view.tag_names()
		tags: tuple = ("user" if mine else "assistant", "replyAction", "replyIcon") if icons else ("user" if mine else "assistant", "replyAction")
		# Fork opens a new chat that ends at this reply.
		links: list[tuple[str, str]] = [("Copy", f"replyCopy{id(message)}"), ("Fork", f"replyFork{id(message)}")] if message["content"].strip() and not mine else []
		if message is self.current["messages"][-1]:
			links.append(("Regenerate", "replyRetry"))
		if self.replyTip is not None:
			self.replyTip.destroy()
			self.replyTip = None
		if not links:
			return

		def copy(event: tk.Event, link: str = links[0][1]) -> str:
			self.root.clipboard_clear()
			self.root.clipboard_append(message["content"].strip())
			done: str = ICONS["Copied"] if icons else "Copied"
			self.view.configure(state="normal")
			first, last = self.view.tag_ranges(link)[:2]
			self.view.insert(first, done, self.view.tag_names(first))
			self.view.delete(f"{first}+{len(done)}c", f"{last}+{len(done)}c")
			self.view.configure(state="disabled")
			return "break"

		def hover(event: tk.Event, link: str, label: str | None) -> None:
			"""Light the icon up and name it in a small note by the pointer; label None means the pointer left."""
			self.view.configure(cursor="hand2" if label else "xterm")
			self.view.tag_configure(link, foreground=TEXT if label else "")
			if self.replyTip is not None:
				self.replyTip.destroy()
				self.replyTip = None
			if label and icons:
				self.replyTip = tk.Label(self.view, text=label, bg="#26262c", fg=TEXT, font=(UI_FONT, 8), padx=6, pady=2)
				self.replyTip.place(x=event.x + 12, y=event.y + 18)

		for number, (label, link) in enumerate(links):
			self.view.tag_bind(link, "<Button-1>", copy if label == "Copy" else (lambda event: self.forkChat(message) or "break") if label == "Fork" else lambda event: self.regenerate() or "break")
			self.view.tag_bind(link, "<Enter>", lambda event, link=link, label=label: hover(event, link, "Fork from here" if label == "Fork" else label))
			self.view.tag_bind(link, "<Leave>", lambda event, link=link: hover(event, link, None))
			self.view.insert("end", "     " if number else "", tags)
			self.view.insert("end", (ICONS[label] if icons else (lang.tr("↻ Regenerate") if label == "Regenerate" else label)), (*tags, link))
		self.view.insert("end", "\n", tags)

	def replyImage(self, target: str) -> bool:
		"""Show an image file a reply points at with ![name](path); False leaves the line as text. Only files on this computer: an address would be fetched from wherever the model chose."""
		if target.lower().startswith("file:///"):
			target = unquote(urlsplit(target).path)
		if re.match(r"^/[a-zA-Z]:/", target):
			target = target[1:]
		if "://" in target or target.startswith(("\\\\", "//")):
			return False
		try:
			path: Path = Path(target)
			if not path.is_absolute():
				folder: str = self.projectFolder(self.folderProject)
				if not folder:
					return False
				path = Path(folder) / path
			# ponytail: 20 MB, read again on every redraw of the chat. Cache the picture if large images make scrolling back slow.
			if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp") or not path.is_file() or path.stat().st_size > 20000000:
				return False
			url: str = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
		except (OSError, ValueError):
			return False
		# A file that is not really an image stays a line of text.
		if not attachmentPreview(url, bounds=(420, 360)):
			return False
		self.renderCapture(url, file=str(path))
		return True

	def renderDiff(self, changed: str) -> None:
		"""One edit in the transcript: a line per file with its added and removed line counts. A click on that line opens the changed lines in green and red, and closes them again."""
		if self.view.get("end-2c") != "\n":
			self.view.insert("end", "\n")
		lines: list[str] = [line.rstrip("\r") for line in changed.split("\n")]
		shown: int = 0
		hidden: str = ""
		# A new file is compared with nothing, which the comparison writes as one removed empty line; a deleted file the other way round.
		empty: str = ""
		for index, line in enumerate(lines):
			head: re.Match | None = re.fullmatch(r"(.+) \((create|delete|modify)\)", line) if line[:1] not in (" ", "+", "-", "@") else None
			if head:
				# Count up to the next file of the same edit.
				body: list[str] = []
				for following in lines[index + 1:]:
					if following[:1] not in (" ", "+", "-", "@") and re.fullmatch(r".+ \((create|delete|modify)\)", following):
						break
					body.append(following)
				empty = {"create": "-", "delete": "+", "modify": ""}[head[2]]
				body = [item for item in body if item != empty or not empty]
				added: int = sum(1 for item in body if item.startswith("+") and not item.startswith("+++ "))
				removed: int = sum(1 for item in body if item.startswith("-") and not item.startswith("--- "))
				taken: set[str] = {name for name in self.view.tag_names() if name.startswith("diffToggle") and self.view.tag_ranges(name)}
				number: int = next(number for number in range(len(taken) + 1) if f"diffToggle{number}" not in taken)
				hidden = f"diffBody{number}"
				# Which edits the reader opened, so they stay open when the chat is drawn again.
				key: tuple[str, str] = (changed, head[1])
				self.view.tag_configure(hidden, elide=key not in self.openDiffs)

				def toggle(event: tk.Event, link: str = f"diffToggle{number}", body: str = hidden, key: tuple[str, str] = key) -> str:
					closed: bool = key in self.openDiffs
					self.openDiffs.remove(key) if closed else self.openDiffs.add(key)
					self.view.tag_configure(body, elide=closed)
					self.view.configure(state="normal")
					first: str = str(self.view.tag_ranges(link)[0])
					self.view.insert(first, "\u25b8" if closed else "\u25be", self.view.tag_names(first))
					self.view.delete(f"{first}+1c")
					self.view.configure(state="disabled")
					return "break"

				self.view.tag_bind(f"diffToggle{number}", "<Button-1>", toggle)
				self.view.tag_bind(f"diffToggle{number}", "<Enter>", lambda event: self.view.configure(cursor="hand2"))
				self.view.tag_bind(f"diffToggle{number}", "<Leave>", lambda event: self.view.configure(cursor="xterm"))
				self.view.insert("end", ("\u25be" if key in self.openDiffs else "\u25b8") + " " + lang.tr({"create": "Created", "delete": "Deleted", "modify": "Edited"}[head[2]]) + " " + head[1] + f"  (+{added} -{removed})\n", ("diffHead", f"diffToggle{number}"))
				shown = 0
			elif line.startswith(("--- ", "+++ ")) or (empty and line == empty):
				continue
			else:
				shown += 1
				# ponytail: 400 lines per file in the chat, the rest counted. Add a full view when long edits need reading here.
				if shown == 401:
					self.view.insert("end", lang.tr("... more changed lines not shown\n"), ("diffPlain", hidden))
				if shown > 400:
					continue
				self.view.insert("end", line + "\n", ("diffAdd" if line.startswith("+") else "diffRemove" if line.startswith("-") else "diffPlain", hidden))

	def showPlan(self, message: dict) -> None:
		"""Draw the reply's checklist, or redraw it in place when the model advances it. A new one goes above the reply's activity row."""
		index: int = next((i for i, known in enumerate(self.planMessages) if known is message), -1)
		position: str = "end"
		if index >= 0:
			position = self.view.index(f"plan{index}.first")
			self.view.delete(position, f"plan{index}.last")
		else:
			self.planMessages.append(message)
			index = len(self.planMessages) - 1
			row: int = next((i for i, known in enumerate(self.activityMessages) if known is message), -1)
			if row >= 0 and self.view.tag_ranges(f"row{row}"):
				position = self.view.index(f"row{row}.first")
		steps: list[str] = message["plan"]["steps"]
		current: int = message["plan"]["current"]
		for number, step in enumerate(steps, 1):
			mark, style = ("✓", "planDone") if number < current else ("●", "planActive") if number == current else ("○", "planTodo")
			self.view.insert(position, f"{mark}  {step}\n", (style, f"plan{index}", "assistant"))
			position = self.view.index(f"plan{index}.last")

	def activityHeader(self, index: int, expanded: bool) -> None:
		message: dict = self.activityMessages[index]
		tag: str = f"row{index}"
		position: str = "end"
		if self.view.tag_ranges(tag):
			position = self.view.index(tag + ".first")
			self.view.delete(position, tag + ".last")

		if self.chatBusy and message is self.busyChat["messages"][-1]:
			# Keep the live status beside the fixed-size animation.
			seconds: int = int(time.monotonic() - self.chatStarted)
			doing: str = (message.get("actions") or [lang.tr("Thinking")])[-1].partition("\n")[0]
			if len(doing) > 70:
				doing = doing[:69] + "\u2026"
			position = self.view.index("end-1c" if position == "end" else position)
			self.view.image_create(position, image=self.dotImage, align="center")
			self.view.tag_add("activityRow", position, position + "+1c")
			self.view.tag_add(tag, position, position + "+1c")
			position = self.view.index(position + "+1c")
			# ponytail: tokens are estimated at four characters each, since no provider reports a count mid-stream; the exact count shows when the reply ends.
			self.view.insert(position, " {}   {}{}{}\n".format(doing, (lang.tr("{0}m").format(seconds // 60) + " " + lang.tr("{0}s").format(seconds % 60) if seconds >= 60 else lang.tr("{0}s").format(seconds)), (lang.tr("  ·  ~{0:,} tokens").format(self.liveChars // 4) if self.liveChars >= 4 else ""), ("  ▼" if expanded else "  ▶")), ("activityRow", tag))
			return
		label: str = lang.tr("Thinking & activity" if self.showThinking.get() else "Tool activity")
		count: int = len(message.get("actions", []))
		parts: list[str] = [label]
		if count:
			parts.append(lang.tr("{0} event" if count == 1 else "{0} events").format(count))
		if self.chatBusy and message is self.busyChat["messages"][-1]:
			parts.append(lang.tr("Working..."))
		else:
			duration = re.search(r"(\d+(?:\.\d+)? s)$", message.get("stats", ""))
			if duration:
				# The stats line is stored in English; only the unit is swapped here.
				parts.append(lang.tr("{0} s").format(duration[1][:-2]))
		arrow: str = "\u25bc" if expanded else "\u25b6"
		self.view.insert(position, arrow + "  " + "  \u00b7  ".join(parts) + "\n", ("activityRow", tag))

	def drawThinkingDots(self, phase: float) -> None:
		width, height = self.dotSize
		frame = Image.new("RGBA", (width * 4, height * 4))
		pen = ImageDraw.Draw(frame)
		radius: float = min(width / 16, height / 8)
		travel: float = height / 2 - radius - 1
		arc: float = math.sin(math.pi * phase)
		for index in range(3):
			x: float = (index + 0.5) * width / 3
			y: float = height / 2
			if self.dotTrick == "wave":
				y -= travel * math.sin(math.pi * min(1, max(0, phase * 2 - index / 2)))
			elif self.dotTrick == "swap":
				x += (1 - index) * width * 2 / 3 * arc ** 2
				y += (index - 1) * travel * math.sin(2 * math.pi * phase)
			elif self.dotTrick == "accordion":
				x += (1 - index) * width / 5 * math.sin(2 * math.pi * phase) ** 2
			elif self.dotTrick == "seesaw":
				y += (index - 1) * travel * math.sin(2 * math.pi * phase)
			elif self.dotTrick == "bounce":
				y -= travel * abs(math.sin(2 * math.pi * phase))
			elif self.dotTrick == "orbit":
				angle: float = 2 * math.pi * (phase + index / 3)
				x += radius * arc * math.cos(angle)
				y += travel * arc * math.sin(angle)
			else:
				x += (1 - index) * radius * arc
				y += travel * arc * math.sin(4 * math.pi * phase + index * 2 * math.pi / 3)
			pen.ellipse(((x - radius) * 4, (y - radius) * 4, (x + radius) * 4, (y + radius) * 4), fill="#754d37")
		self.dotImage.paste(frame.reduce(4))

	def tickActivity(self, started: float) -> None:
		if not self.chatBusy or started != self.chatStarted:
			return
		elapsed: float = time.monotonic() - started
		cycle: int = int(elapsed / 2)
		if cycle != self.dotFrame:
			self.dotFrame = cycle
			self.dotTrick = random.choice([name for name in ("wave", "swap", "wiggle", "accordion", "seesaw", "bounce", "orbit") if name != self.dotTrick])
		index: int = len(self.activityMessages) - 1
		if self.current is self.busyChat and index >= 0 and self.activityMessages[index] is self.busyChat["messages"][-1] and self.view.tag_ranges(f"row{index}"):
			self.drawThinkingDots(min(1.0, (elapsed % 2) / 1.55))
			if self.dotSecond != int(elapsed):
				self.dotSecond = int(elapsed)
				self.view.configure(state="normal")
				self.activityHeader(index, bool(self.view.tag_ranges(f"details{index}")))
				self.view.configure(state="disabled")
		self.root.after(40, self.tickActivity, started)

	def toggleActivity(self, event: tk.Event) -> str:
		for tag in self.view.tag_names(f"@{event.x},{event.y}"):
			if not tag.startswith("row"):
				continue
			index: int = int(tag[3:])
			message: dict = self.activityMessages[index]
			details: str = f"details{index}"
			expanded: bool = bool(self.view.tag_ranges(details))
			self.view.configure(state="normal")
			if expanded:
				self.view.delete(details + ".first", details + ".last")
			else:
				text: str = "\n".join(message.get("actions", []))
				if self.showThinking.get() and message.get("reasoning"):
					text = message["reasoning"].strip() + "\n" + text
				stats: str = message.get("stats", "")
				if stats and not stats.lower().startswith(("error", "stopped")):
					text = text.rstrip() + "\n" + lang.stats(stats)
				tags: tuple = ("thinking", details) if text.strip() else ("thinking", details, "waitingActivity")
				self.view.insert(tag + ".last", "{}\n".format((text.rstrip() or lang.tr("Waiting for activity..."))), tags)
			self.activityHeader(index, not expanded)
			self.view.configure(state="disabled")
			break
		return "break"

	def updateActivity(self, reply: dict, kind: str, text: str) -> None:
		index: int = len(self.activityMessages) - 1
		if index < 0 or self.activityMessages[index] is not reply:
			return
		details: str = f"details{index}"
		expanded: bool = bool(self.view.tag_ranges(details))
		if kind == "reasoning" and (not expanded or not self.showThinking.get()):
			return
		atBottom: bool = self.view.yview()[1] >= 0.999
		self.view.configure(state="normal")
		if expanded:
			start: str = details + ".first"
			end: str = details + ".last"
			if "waitingActivity" in self.view.tag_names(start):
				self.view.delete(start, end)
				self.view.insert(f"row{index}.last", "\n", ("thinking", details))
			if kind == "activity" and self.view.compare(start, "!=", end + "-1c"):
				text = "\n" + text
			self.view.insert(end + "-1c", text, ("thinking", details))
		if kind == "activity":
			self.activityHeader(index, expanded)
		self.view.configure(state="disabled")
		if atBottom:
			self.view.yview_moveto(1.0)

	def appendLive(self, text: str, tags: tuple) -> None:
		# Follow new text only when the reader is already at the bottom, so scrolling up to read stays put.
		atBottom: bool = self.view.yview()[1] >= 0.999
		self.view.configure(state="normal")
		if self.liveOffset is None:
			# A stretch of reply text starts here: after the activity row, a diff, a screenshot or a redraw of the chat.
			self.liveOffset = len(self.busyChat["messages"][-1]["content"]) - len(text)
			self.view.mark_set("liveText", "end-1c")
			self.view.mark_gravity("liveText", "left")
		# The new words show at once as typed; the stretch is drawn again with its formatting a moment later.
		self.view.insert("end", text, tags)
		self.view.configure(state="disabled")
		if atBottom:
			self.view.yview_moveto(1.0)
		if self.liveTimer is None:
			self.liveTimer = self.root.after(150, self.formatLive)

	def formatLive(self, close: bool = False) -> None:
		"""Draw the running stretch of the reply again from its Markdown. close ends the stretch, before something else is added below it."""
		if self.liveTimer is not None:
			self.root.after_cancel(self.liveTimer)
			self.liveTimer = None
		if self.liveOffset is None:
			return
		offset: int = self.liveOffset
		if close:
			self.liveOffset = None
		if not self.chatBusy or self.busyChat is not self.current or "liveText" not in self.view.mark_names():
			self.liveOffset = None
			return
		top: float = self.view.yview()[0]
		atBottom: bool = self.view.yview()[1] >= 0.999
		self.view.configure(state="normal")
		self.view.delete("liveText", "end-1c")
		# ponytail: pictures are left as their text line until the reply ends; drawing one again every 150 ms would read the file each time.
		# ponytail: the whole stretch is drawn again each time, so a very long reply costs more per redraw. Draw only from its last blank line if typing out gets slow.
		insertMarkdown(self.view, self.busyChat["messages"][-1]["content"][offset:].lstrip("\n"), "assistant")
		# The next words go on typing at the end of the last line, not on a line of their own.
		if not close and self.view.compare("end-2c", ">", "liveText"):
			self.view.delete("end-2c")
		self.view.configure(state="disabled")
		# Reading further up stays where it is.
		self.view.yview_moveto(1.0 if atBottom else top)

	def showFind(self, event: tk.Event | None = None) -> str | None:
		if not self.findBar.winfo_viewable():
			return None
		self.findTools.pack(side="left")
		self.findEntry.focus_set()
		self.findEntry.selection_range(0, "end")
		self.findInChat(0)
		return "break"

	def hideFind(self, event: tk.Event | None = None) -> None:
		self.findTools.pack_forget()
		self.findInChat(0)
		self.input.focus_set()

	def findInChat(self, step: int) -> None:
		"""Mark every match of the find box in the open chat and show the next (1), previous (-1) or same (0) one. Clears the marks when the bar is hidden or empty."""
		for area in self.findAreas:
			if area.winfo_exists():
				area.tag_remove("find", "1.0", "end")
				area.tag_remove("findCurrent", "1.0", "end")
		self.findAreas = []
		query: str = self.findEntry.get()
		if not query or not self.findTools.winfo_manager():
			self.findCount.config(text="")
			return

		# User messages are separate text widgets embedded in the transcript; each is placed by where its window sits.
		areas: list[tuple[tk.Text, str]] = [(self.view, "")]
		for _, name, index in self.view.dump("1.0", "end", window=True):
			children: list[tk.Widget] = self.view.nametowidget(name).winfo_children() if name else []
			if children and isinstance(children[0], tk.Text):
				areas.append((children[0], index))

		# Each hit: sort key (place in the transcript, then inside the message), its widget, where it starts, where to scroll.
		hits: list[tuple[tuple[int, ...], tk.Text, str, str]] = []
		for area, anchor in areas:
			start: str = area.search(query, "1.0", "end", nocase=True)
			if start:
				area.tag_configure("find", background="#5c4a12")
				area.tag_configure("findCurrent", background="#d9a520", foreground="#101014")
				area.tag_raise("find")
				area.tag_raise("findCurrent")
				self.findAreas.append(area)
			while start:
				after: str = area.index(f"{start}+{len(query)}c")
				area.tag_add("find", start, after)
				hits.append((tuple(int(part) for part in (anchor or start).split(".") + start.split(".")), area, start, anchor or start))
				start = area.search(query, after, "end", nocase=True)

		if not hits:
			self.findCount.config(text="No matches")
			return
		hits.sort(key=lambda hit: hit[0])
		self.findIndex = 0 if query != self.findQuery else (self.findIndex + step) % len(hits)
		self.findQuery = query
		hit: tuple[tuple[int, ...], tk.Text, str, str] = hits[self.findIndex]
		hit[1].tag_add("findCurrent", hit[2], f"{hit[2]}+{len(query)}c")
		self.view.see(hit[3])
		self.findCount.config(text=f"{self.findIndex + 1} of {len(hits)}")

	def browseHistory(self, event: tk.Event) -> str | None:
		if event.state & SHORTCUT_MODIFIERS or self.input.tag_ranges("sel") or self.pendingSend:
			return None
		older: bool = event.keysym == "Up"
		if older:
			if self.input.compare("insert display linestart", ">", "1.0"):
				return None
		elif self.historyIndex is None or self.input.compare("insert display lineend", "<", "end-1c"):
			return None

		messages: list[dict] = self.current["messages"]
		index: int = len(messages) if self.historyIndex is None else self.historyIndex
		step: int = -1 if older else 1
		index += step
		while 0 <= index < len(messages):
			message: dict = messages[index]
			if message["role"] == "user" and message["content"]:
				break
			index += step
		if index < 0:
			return "break"

		if self.historyIndex is None:
			self.historyDraft = self.input.get("1.0", "end-1c")
		self.historyIndex = index if index < len(messages) else None
		text: str = self.historyDraft if self.historyIndex is None else messages[index]["content"]
		self.input.replace("1.0", "end-1c", text)
		self.input.mark_set("insert", "end-1c")
		self.input.see("insert")
		return "break"

	def onEnter(self, event: tk.Event) -> str | None:
		if event.state & 0x0001:  # Shift held: normal new line
			return None
		self.send()
		return "break"

	def toggleGoal(self) -> None:
		if self.goal:
			if self.goal.paused.is_set():
				self.goal.paused.clear()
				self.goalButton.configure(text="Pause goal")
				self.showChatStatus("Goal resumed.")
			else:
				self.goal.paused.set()
				self.goalButton.configure(text="Resume goal")
				self.showChatStatus("Pausing before the next action.")
			return

		if self.chatBusy or self.pendingSend or not self.current:
			return

		saved: dict | None = self.current.get("goal")
		if self.goalArmed:
			self.goalArmed = False
			self.storeControl("goal_enabled", False)
			self.goalButton.configure(text="Goal: Saved" if saved else "Goal: Off")
			return

		if saved:
			choice: int | None = self.popup(self.goalButton.winfo_rootx(), self.goalButton.winfo_rooty(), ["Resume saved goal", "Start a new goal"])
			if choice is None:
				return
			if choice == 0:
				if not self.modelReady():
					return
				skipReview: bool = self.autonomous and _desktop.fullAccess(self.desktop, self.current["id"])
				if not skipReview and not self.prompt("Resume goal", lang.tr("{0}\n\n{1}\n\nResume using the permissions shown in the composer.").format(saved['objective'][:420], saved.get('note', '')[:400]), "Resume"):
					return
				self.current["messages"].append({"role": "user", "content": "Resume the saved goal. Recheck current state before acting.\n" + saved["objective"]})
				self.generate(saved)
				return

		self.goalArmed = True
		self.storeControl("goal_enabled", True)
		self.goalButton.configure(text="Goal: On")
		self.showChatStatus("Goal Mode stays on. Pause or stop at any time.")
		self.input.focus_set()

	def sendDraft(self) -> tuple:
		return (self.current["id"], self.input.get("1.0", "end-1c"), tuple(self.pendingImages), tuple(self.pendingDocuments), self.chatModel.get(), self.modelFile.get(), self.goalArmed, self.autonomous, self.desktop)

	def send(self, local: bool = True, voiceWindow: str | None = None) -> None:
		text: str = self.input.get("1.0", "end").strip()
		workflow = _workflows.REQUEST.match(text)
		if workflow and (self.chatBusy or self.pendingSend or self.readingDrop or self.pendingImages or self.pendingDocuments or self.planning or self.goalArmed or not local):
			self.showChatStatus("Use workflows in an idle chat without attachments, planning or goals.", transient=True)
			return
		if text.lower() == "/help":
			self.input.delete("1.0", "end")
			self.prompt("Help", HELP)
			return
		if self.chatBusy and text:
			if self.current is not self.busyChat:
				self.showChatStatus("Another chat is replying. Messages can be queued there.", transient=True)
			elif self.pendingImages or self.pendingDocuments:
				self.showChatStatus("Attachments can be sent when this reply ends.", transient=True)
			else:
				self.current.setdefault("queued", []).append(text)
				self.input.delete("1.0", "end")
				self.historyIndex = None
				self.historyDraft = ""
				self.showQueue()
			return
		if self.chatBusy or self.pendingSend or self.readingDrop or (not text and not self.pendingImages and not self.pendingDocuments):
			return
		if workflow or (local and self.desktop and (self.desktop.target or voiceWindow is not None) and not self.planning and not self.goalArmed and not self.pendingImages and not self.pendingDocuments):
			try:
				full: bool = _desktop.fullAccess(self.desktop, self.current["id"])
				browser = None if IS_WINDOWS or not self.desktop else self.desktop.browser
				if workflow:
					desktopCalls = _workflows.workflow(text, voiceWindow is not None, self.prompt, voiceWindow or "", full, browser)
					if not desktopCalls:
						self.input.delete("1.0", "end")
						return
					if not self.desktop:
						raise ValueError("Enable Desktop Control before running workflows.")
				else:
					desktopCalls = _desktop.localCommands(text, voiceWindow, full, browser, getattr(self.desktop, "recent", None))
				for call in desktopCalls:
					if self.desktop.target and call["name"] in _desktop.FULL_COMMANDS:
						raise ValueError("Opening apps and switching windows require Desktop Full control.")
				if desktopCalls and not self.desktop.target and not voiceWindow and desktopCalls[0]["name"] not in _desktop.FULL_COMMANDS:
					raise ValueError("Focus an app outside Daedalus and repeat the voice command.")
			except (ValueError, OSError) as error:
				self.input.delete("1.0", "end")
				self.showChatStatus(str(error), transient=True)
				return

			if desktopCalls:
				self.submitDraft(text, desktopCalls)
				return

		if not _plugin_turn.direct(text) and self.chatModel.get() == LOCAL_MODEL:
			if not serverReady():
				draft: tuple = self.sendDraft()
				self.showChatStatus("Model loading... Your message will send automatically.")
				if not self.busy:
					self.start()
					if not self.busy and not serverReady():
						if self.chatStatus.cget("text") == lang.tr("Model loading... Your message will send automatically."):
							self.showChatStatus("Model did not start. Check Settings for details.")
						return
				self.pendingSend = draft
				self.drawAction(self.actionHighlighted)
				return
		self.submitDraft(text)

	def showQueue(self) -> None:
		for row in self.queueFrame.winfo_children():
			row.destroy()
		queued: list[str] = self.current.get("queued", []) if self.current else []
		if not queued:
			self.queueFrame.pack_forget()
			self.fitComposer()
			return
		for index, text in enumerate(queued):
			row: tk.Frame = tk.Frame(self.queueFrame, bg=PANEL)
			row.pack(fill="x")
			line: str = " ".join(text.split())
			tk.Label(row, text=lang.tr("Queued: {0}").format((line[:89] + "…" if len(line) > 90 else line)), bg=PANEL, fg=MUTED, font=(UI_FONT, 9), anchor="w").pack(side="left", fill="x", expand=True)
			ttk.Button(row, text="✕", style="Tool.TButton", cursor="hand2", command=lambda index=index: self.dropQueued(index)).pack(side="right")
			ttk.Button(row, text="✎ Edit", style="Tool.TButton", cursor="hand2", command=lambda index=index: self.editQueued(index)).pack(side="right")
			ttk.Button(row, text="↑ Send now", style="Tool.TButton", cursor="hand2", command=lambda index=index: self.sendNow(index)).pack(side="right")
		self.queueFrame.pack(side="top", fill="x", before=self.previews if self.previews.winfo_manager() else self.input)
		self.queueFrame.update_idletasks()
		self.fitComposer()

	def dropQueued(self, index: int) -> None:
		queued: list[str] = self.current.get("queued", [])
		if index < len(queued):
			del queued[index]
		if not queued:
			self.current.pop("queued", None)
		self.showQueue()

	def editQueued(self, index: int) -> None:
		"""Move this queued line back into the box to change it; sending it queues it again, after the others."""
		queued: list[str] = self.current.get("queued", [])
		if index >= len(queued):
			return
		if self.input.get("1.0", "end").strip():
			self.showChatStatus("Send or clear your draft first, then edit.", transient=True)
			return
		self.input.replace("1.0", "end-1c", queued[index])
		self.input.mark_set("insert", "end-1c")
		self.dropQueued(index)
		self.input.focus_set()

	def sendNow(self, index: int) -> None:
		"""Send this queued line at once, stopping the running reply first; the other lines stay queued."""
		if self.chatBusy and self.current is not self.busyChat:
			self.showChatStatus("Another chat is replying. Send this when it ends.", transient=True)
			return
		queued: list[str] = self.current.get("queued", [])
		if index >= len(queued):
			return
		text: str = queued.pop(index)
		if not queued:
			self.current.pop("queued", None)
		self.showQueue()
		if self.chatBusy:
			self.sendAfterStop = text
			self.stopGenerating()
		else:
			self.sendText(text)

	def sendQueue(self) -> None:
		"""Send the current chat's queued messages as one."""
		text: str = "\n\n".join(self.current.pop("queued", []))
		self.showQueue()
		if text:
			self.sendText(text)

	def sendText(self, text: str) -> None:
		"""A draft in the box joins the text instead of being sent half typed."""
		draft: str = self.input.get("1.0", "end-1c")
		self.input.replace("1.0", "end-1c", text + ("\n\n" + draft if draft.strip() else ""))
		if not draft.strip() and not self.pendingImages and not self.pendingDocuments:
			self.send(local=False)

	def submitDraft(self, text: str, desktopCalls: list[dict] | None = None) -> None:
		if self.goalArmed:
			if not text:
				self.showChatStatus("Describe the goal before sending.")
				return

		if self.draftProject:
			self.projects[self.draftProject].append(self.current["id"])
			self.draftProject = ""

		message: dict = {"role": "user", "content": text}
		if self.pendingDocuments:
			message["documents"] = self.pendingDocuments
			self.pendingDocuments = []
		if self.pendingImages:
			message["images"] = self.pendingImages
			self.pendingImages = []
		if "images" in message or "documents" in message:
			self.previews.delete("all")
			for card in self.previews.winfo_children():
				card.destroy()
			self.layoutAttachments()
		self.current["messages"].append(message)
		if self.current["title"] == "New chat":
			title: str = message["documents"][0]["name"] if not text and message.get("documents") else text
			self.current["title"] = chatTitle(title)
		if self.current not in self.conversations:
			self.conversations.insert(0, self.current)
		self.historyIndex = None
		self.historyDraft = ""
		self.input.delete("1.0", "end")
		self.generate(desktopCalls=desktopCalls)

	def regenerate(self) -> None:
		messages: list[dict] = self.current["messages"]
		if self.chatBusy or self.pendingSend or not messages:
			return
		request: dict = messages[-2] if len(messages) > 1 and messages[-1]["role"] == "assistant" else messages[-1]
		if not _plugin_turn.direct(request["content"]) and not self.modelReady():
			return
		if self.current["messages"][-1]["role"] == "assistant":
			self.current["messages"].pop()
			# A reply thrown away teaches too: what it was built on is trusted less.
			try:
				recall.doubt(self.current["id"])
			except sqlite3.Error as error:
				_logs.failure("daedalus", "Memory could not note the rejected reply", error)
		if self.current["messages"]:
			self.generate()

	def modelReady(self) -> bool:
		if self.chatModel.get() != LOCAL_MODEL or serverReady():
			return True
		self.showChatStatus("The model is not running. Press Start in Settings (or wait for it to finish loading).")
		return False

	def storeControl(self, key: str, enabled: bool | str | None) -> None:
		self.settings[key] = enabled
		try:
			writeJson(Path(SETTINGS_PATH), {**loadSettings(), key: enabled})
		except OSError as error:
			self.prompt("Could not save permissions", lang.tr("The change applies to this session only. {0}").format(error))

	def restoreControls(self) -> None:
		if self.historyIndex is not None:
			self.input.replace("1.0", "end-1c", self.historyDraft)
			self.historyIndex = None
		self.restoreGoalMode()
		if self.desktop:
			if self.desktop.revoked.is_set():
				self.storeControl("desktop_full", False)
				self.disableDesktop()
				return
			if self.desktop.target or (not IS_WINDOWS and self.desktop.session != self.current["id"]):
				self.disableDesktop()
			else:
				if self.desktop.session != self.current["id"]:
					self.desktop.recent = None
					self.desktop.numbered = None
					if self.sharing:
						self.toggleView()
				self.desktop.session = self.current["id"]
				return
		if self.settings["desktop_full"] is True and IS_WINDOWS and _desktop.win32gui is not None:
			self.enableDesktop("")

	def restoreGoalMode(self) -> None:
		saved: bool = bool(self.current.get("goal"))
		self.goalArmed = not saved and self.settings["goal_enabled"] is True
		label: str = "Goal: On" if self.goalArmed else "Goal: Off"
		self.goalButton.configure(text="Goal: Saved" if saved else label)

	def disableDesktop(self) -> None:
		if self.sharing:
			self.toggleView()
		if self.desktop:
			_logs.record("desktop", "Access revoked")
			self.desktop.revoked.set()
			self.desktop.thread.join(timeout=0.2)
			self.desktop = None
		self.desktopButton.configure(text="Desktop: Off")

	def showBar(self) -> None:
		if self.closing or not self.current:
			return
		if self.commandBar and self.commandBar.winfo_exists():
			self.commandBar.lift()
			return
		desktop = self.desktop
		session: str = self.current["id"]
		window: str = ""
		if desktop:
			window = desktop.target
			if not window:
				window = _desktop.activeWindow() if IS_WINDOWS else desktop.activeWindow()
		bar = tk.Toplevel(self.root, bg=PANEL)
		self.commandBar = bar
		bar.title("Daedalus")
		bar.attributes("-topmost", True)
		bar.resizable(False, False)
		entry = tk.Entry(bar, width=38, font=(UI_FONT, 12), bg=SHELL, fg=TEXT, insertbackground=TEXT, relief="flat")
		entry.pack(side="left", padx=8, pady=8, ipady=5)

		def submit(event: tk.Event | None = None) -> None:
			text: str = entry.get().strip()
			if not text:
				return
			if not self.current or session != self.current["id"] or desktop is not self.desktop or (desktop and desktop.revoked.is_set()):
				bar.destroy()
				self.showChatStatus("Chat or desktop access changed. Reopen the command bar.", transient=True)
				return
			if self.chatBusy or self.pendingSend or self.readingDrop or self.input.get("1.0", "end-1c") or self.pendingImages or self.pendingDocuments:
				bar.title("Finish the current draft or reply first")
				return
			self.stopTalk()
			bar.destroy()
			self.input.insert("1.0", text)
			self.send(voiceWindow=window)

		def stop() -> None:
			self.stopTalk()
			if self.chatBusy or self.pendingSend:
				self.stopGenerating()
			bar.destroy()

		ttk.Button(bar, text="Send", command=submit, style="Tool.TButton").pack(side="left")
		ttk.Button(bar, text="Stop", command=stop, style="Tool.TButton").pack(side="left", padx=6)
		bar.bind("<Escape>", lambda event: stop())
		entry.bind("<Return>", submit)
		entry.focus_force()

	def bindBarKey(self, shortcut: str) -> None:
		modifiers, key = _bar_key.shortcutParts(shortcut)
		symbol: str = key
		if key == "Space" or (len(key) == 1 and "Shift" not in modifiers):
			symbol = key.lower()
		sequence: str = "<" + modifiers.replace("Ctrl", "Control").replace("+", "-") + "-" + symbol + ">"
		if self.barBinding:
			self.root.unbind(*self.barBinding)
		self.barBinding = (sequence, self.root.bind(sequence, lambda event: self.showBar(), add="+"))
		self.barShortcut = modifiers + "+" + key

	def toggleBarKey(self) -> None:
		if self.barKey:
			self.barKey.stdin.close()
			self.barKey = None
			return
		script: str = str(Path(__file__).resolve().parents[1] / "tools" / "_bar_key.py")
		python: str = sys.executable
		try:
			if not IS_WINDOWS and os.environ.get("XDG_SESSION_TYPE") == "wayland":
				python = "/usr/bin/python3"
			elif not IS_WINDOWS and os.environ.get("WSL_DISTRO_NAME"):
				python = "python.exe"
				script = subprocess.check_output(["wslpath", "-w", script], text=True, timeout=3).strip()
			process = subprocess.Popen([python, "-I", "-B", script, self.barShortcut], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=NO_WINDOW)
		except (OSError, subprocess.SubprocessError) as error:
			self.showChatStatus(str(error), transient=True)
			return
		self.barKey = process

		def emergency() -> None:
			if self.barKey is process:
				self.stopTalk()
				if self.desktop:
					self.toggleDesktop()

		def watch() -> None:
			for line in process.stdout:
				if self.closing or self.barKey is not process:
					return
				if line.strip() == "stop":
					self.root.after(0, emergency)
				elif line.strip() == "escape":
					self.root.after(0, lambda: self.stopTalk() if self.barKey is process and self.talkDraft is not None and not self.reviewWindow and not (self.desktop and self.desktop.monitoring) else None)
				elif line.strip() == "show":
					self.root.after(0, lambda: self.showBar() if self.barKey is process else None)
				else:
					self.root.after(0, lambda: self.showChatStatus(f"Global {self.barShortcut} enabled.", transient=True))
			if not self.closing and self.barKey is process:
				self.root.after(0, unavailable)

		def unavailable() -> None:
			if self.barKey is process:
				self.barKey = None
				self.showChatStatus(f"Global shortcut unavailable. Use {self.barShortcut} inside Daedalus.", transient=True)

		threading.Thread(target=watch, daemon=True).start()

	def testAccess(self, choice: int) -> None:
		if self.testingInput or self.talkDraft is not None or self.recorder or self.transcribing or self.chatBusy or voice.speaking():
			self.showChatStatus("Stop voice chat and finish pending work first.", transient=True)
			return
		desktop: _desktop.Grant | None = self.desktop
		if choice == 11 and (not voice.installed() or not voice.modelReady()):
			self.showChatStatus("Install the local voice model first.", transient=True)
			return
		if choice == 8 and not desktop:
			self.showChatStatus("Enable Desktop first.", transient=True)
			return
		message: str = "Speak for up to six seconds. This checks sound levels without transcribing or saving audio."
		if choice == 11:
			message = "Say a command such as select all then copy. Check the interpretation without performing any actions."
		if choice == 8:
			message = "Focus the approved window within three seconds. With Full control this checks the active window. One local capture is discarded without sending it to a model."
		if not self.prompt("Test access?", message, "Start"):
			return
		self.testingInput = True
		probe = voice.VoiceTurn()
		probe.probe = choice == 7
		probe.language = self.commandLanguage

		def checkWindow() -> None:
			try:
				if probe.stop.wait(3) or desktop.revoked.is_set():
					raise ValueError("Window test cancelled.")
				window: str = desktop.target or (_desktop.activeWindow() if IS_WINDOWS else desktop.activeWindow())
				view = _live.View(desktop, window, probe.stop)
				view.sample(True)
				if not view.latest:
					raise ValueError(view.error or "No window image.")
				probe.status = "Window capture succeeded."
			except Exception as error:
				probe.error = str(error)
			finally:
				probe.done.set()

		def report() -> None:
			if not probe.done.is_set():
				self.root.after(100, report)
				return
			self.testingInput = False
			result: str = probe.error or probe.status
			if choice == 11 and probe.text:
				try:
					steps: list[dict] = _desktop.localCommands(probe.text, "")
					result = probe.text + "\n\n" + ("\n".join(step["name"] + " " + step["arguments"] for step in steps) or "No local command matched.")
				except ValueError as error:
					result = str(error)
			if result in ("Listening", "Starting"):
				result = "No sustained sound detected."
			self.prompt("Access test", result)

		self.root.after(6000 if choice == 7 else 12000, probe.stop.set)
		threading.Thread(target=checkWindow if choice == 8 else probe.listen, daemon=True).start()
		report()

	def desktopOptions(self, event: tk.Event) -> None:
		from ui.desktop_options import diagnostics

		action: str = "Disable" if self.barKey else "Enable"
		choice: int | None = self.popup(event.x_root, event.y_root, ["Check desktop and voice setup", "Pointer: strict", "Pointer: controller drift up to 4 px", "Floating command bar", action + " global " + self.barShortcut, "Takeover sensitivity", "Desktop confirmations", "Test microphone", "Test window access", "Command bar shortcut", "Resume interrupted chain", "Practice voice commands"])
		if choice == 0:
			self.prompt("Desktop and voice setup", diagnostics())
		elif choice == 9:
			selection: str | None = self.prompt("Command bar shortcut", "Use Ctrl+Shift, Ctrl+Alt or Alt+Shift with Space, a letter or F1 through F11.", "Save", self.barShortcut)
			if not selection:
				return
			try:
				self.bindBarKey(selection)
			except ValueError as error:
				self.prompt("Command bar shortcut", str(error))
				return
			restart: bool = self.barKey is not None
			if restart:
				self.toggleBarKey()
			self.storeControl("bar_shortcut", self.barShortcut)
			if restart:
				self.root.after(250, lambda: self.toggleBarKey() if not self.barKey else None)
		elif choice == 10:
			if not self.desktop or not self.pausedChain or self.chatBusy or self.planning or self.pendingSend or self.goalArmed or self.talkDraft is not None or self.pendingImages or self.pendingDocuments or self.input.get("1.0", "end-1c"):
				self.showChatStatus("Enable Desktop, stop voice chat and clear the draft before resuming a paused chain.", transient=True)
				return
			session, expiry, target, remaining = self.pausedChain
			grant = self.desktop
			if session != self.current["id"] or time.monotonic() > expiry or grant.target != target:
				self.pausedChain = None
				self.showChatStatus("The paused chain expired or the approved target changed.", transient=True)
				return
			detail: str = "\n".join(step["name"] + " " + step["arguments"] for step in remaining)
			if self.prompt("Resume remaining steps?", "Check the interrupted step yourself. It will not run again.\n\n" + detail, "Resume") and self.desktop is grant and self.current["id"] == session and not self.chatBusy and not grant.revoked.is_set():
				self.pausedChain = None
				self.submitDraft("Resume approved desktop steps", remaining)
		elif choice in (7, 8, 11):
			self.testAccess(choice)
		elif choice in (1, 2):
			if not self.desktop:
				self.showChatStatus("Enable Desktop first. Pointer settings last for this grant.", transient=True)
				return
			self.desktop.tolerance = 4 if choice == 2 else 0
			self.showChatStatus(f"Pointer tolerance: {self.desktop.tolerance} px", transient=True)
		elif choice == 3:
			self.showBar()
		elif choice == 4:
			self.toggleBarKey()
		elif choice == 5:
			if not self.desktop:
				self.showChatStatus("Enable Desktop first.", transient=True)
				return
			level: int | None = self.popup(event.x_root, event.y_root, ["Sensitive (5 px)", "Normal (10 px)", "Relaxed (16 px)", "Controller (adaptive drift)"], 1)
			if level is not None:
				self.desktop.drift = (5, 10, 16, 32)[level]
		elif choice == 6:
			if not self.desktop:
				self.showChatStatus("Enable Desktop first.", transient=True)
				return
			mode: int | None = self.popup(event.x_root, event.y_root, ["Sensitive actions and clicks", "Every action", "Use existing chat permissions"])
			if mode is not None:
				self.desktop.reviewMode = ("sensitive", "every", "existing")[mode]

	def toggleDesktop(self) -> None:
		if self.desktop:
			self.stopTalk()
			self.disableDesktop()
			self.storeControl("desktop_full", False)
			if self.chatBusy:
				self.stopGenerating()
				if self.reviewWindow:
					self.reviewWindow.destroy()
					self.reviewWindow = None
			return

		if self.chatBusy or not self.current:
			self.showChatStatus("Enable Desktop Control before sending your request.")
			return
		if IS_WINDOWS and _desktop.win32gui is None:
			self.prompt("Desktop Control", "Windows and the desktop packages in tools/requirements.txt are required.")
			return

		options: list[str] = ["One window", "Full control"]
		x: int = self.desktopButton.winfo_rootx()
		y: int = self.desktopButton.winfo_rooty()
		host: bool | None = False
		if not IS_WINDOWS:
			from tools import _desktop_link
			if os.environ.get("WSL_DISTRO_NAME"):
				platform: int | None = self.popup(x, y, ["Automatic · Full control of Linux and Windows", "Linux apps only", "Windows host apps only"])
				if platform is None:
					return
				host = None if platform == 0 else platform == 2
		scope: int | None = 1 if host is None else self.popup(x, y, options)
		if scope is None:
			return

		target: str = ""
		description: str = "Allow this chat to inspect and operate all external application windows, including windows opened later? It can type, click, use shortcuts and change data."
		if scope == 0:
			try:
				windows: dict[str, str] = _desktop.windows() if IS_WINDOWS else _desktop_link.windows(host)
			except (OSError, ValueError, subprocess.SubprocessError) as error:
				self.prompt("Desktop Control", str(error))
				return
			if not windows:
				self.prompt("Desktop Control", "Open a separate application window first.")
				return
			index: int | None = self.popup(x, y, [f"{title[:64]} ({key})" for key, title in windows.items()])
			if index is None:
				return
			target = list(windows)[index]
			description = lang.tr("Allow this chat to inspect and operate {0} ({1})? Ask first and Autonomous still apply.").format(windows[target], target)

		description += "\n\nWindow titles, accessible text and results go to the selected model. Click previews and input verification use local window images. Full-desktop captures require manual approval. Sensitive actions and clicks ask first by default. Right-click Desktop to change confirmations. "
		if host is None:
			description = "Automatic switching between Linux and Windows host apps\n\n" + description
			description += "Click Desktop, press Ctrl+Shift+F12 in Daedalus or press Ctrl+Alt+F12 on Windows to revoke both desktops. "
		elif IS_WINDOWS or host:
			description += "Press Ctrl+Alt+F12 or click the Desktop button to revoke access. "
		else:
			description += "Click Desktop or press Ctrl+Shift+F12 in Daedalus to revoke access. "
		if not IS_WINDOWS and host is not None:
			description = ("Windows host apps\n\n" if host else "Linux apps\n\n") + description
		if target:
			description += "Switching chats or models revokes this window grant."
		else:
			if IS_WINDOWS:
				description += "Full control persists across chats, providers and restarts. "
			description += "With Autonomous enabled, tools can delete files, install and run plugins, capture screenshots and share data without further confirmation."
		if not self.prompt("Desktop Control", description, "Enable"):
			return

		self.enableDesktop(target, host)
		if self.desktop and IS_WINDOWS:
			self.storeControl("desktop_full", not target)

	def enableDesktop(self, target: str, host: bool | None = False) -> None:
		def emergency(grant: _desktop.Grant) -> None:
			if self.desktop is grant:
				self.stopEvent.set()
				self.pausedChain = getattr(grant, "checkpoint", None)
				if self.pausedChain:
					self.events.put(("chat_delta", (grant.session, "activity", "Chain paused. Re-enable Desktop and right-click it to review remaining steps within 90 seconds.")))
				self.events.put(("desktop_stop", grant))

		try:
			if IS_WINDOWS:
				self.desktop = _desktop.Grant(self.current["id"], target, emergency)
			else:
				from tools import _desktop_link
				if host is None and not target:
					self.desktop = _desktop_link.AutomaticGrant(self.current["id"], emergency)
				else:
					self.desktop = _desktop_link.LinkedGrant(self.current["id"], target, emergency, bool(host))
		except (ValueError, OSError, subprocess.SubprocessError) as error:
			self.prompt("Desktop Control", str(error))
			return
		_logs.record("desktop", "One window enabled" if target else "Full control enabled")
		self.desktopButton.configure(text="Desktop: One window" if target else "Desktop: Full control")
		if host is None and not target:
			self.desktopButton.configure(text="Linux + Windows · Full control")
		elif not IS_WINDOWS:
			self.desktopButton.configure(text=("Windows" if host else "Linux") + (" · One window" if target else " · Full control"))

	def togglePermissions(self) -> None:
		if self.chatBusy:
			return

		# Changing the mode also takes back every "Always in this chat" answer given in the open chat.
		if self.current:
			self.alwaysAllowed.pop(self.current["id"], None)
		modes: list[str] = ["Ask first", "Plan first", "Autonomous"]
		choice: int | None = self.popup(self.permissionButton.winfo_rootx(), self.permissionButton.winfo_rooty() + self.permissionButton.winfo_height(), modes, 1 if self.planning else 2 if self.autonomous else 0)
		if choice is None:
			return
		# Plan first sits on top of the other two: reading tools still ask or not as before.
		self.planning = choice == 1
		if choice == 0:
			self.autonomous = False
		elif choice == 2 and not self.autonomous:
			model: str = self.chatModel.get()
			disclosure: str = "" if model == LOCAL_MODEL else "\n\nThis provider can use its own tools and Daedalus tools. File contents, search results and command output can be sent to the cloud without further approval."
			self.autonomous = self.prompt("Autonomous tools", lang.tr("Allow {0} and other selected providers to read and change files and run commands without asking?{1}\n\nCommands run as you and can access other folders, credentials and the network. With Desktop Full control, file deletion, plugin installation and MCP calls can run without confirmation. Desktop confirmation settings still apply. Shell commands and native tools can act independently. This applies across chats, providers and restarts until you select Ask first. Cloud providers can receive your data.").format(model, disclosure), "Enable") is not None


		self.storeControl("autonomous", self.autonomous)
		self.permissionButton.configure(text=self.permissionLabel())

	def permissionLabel(self) -> str:
		return "Plan first ▾" if self.planning else "Autonomous ▾" if self.autonomous else "Ask first ▾"

	def showChatStatus(self, text: str, transient: bool = False) -> None:
		if self.statusTimer is not None:
			self.root.after_cancel(self.statusTimer)
			self.statusTimer = None

		# Full tool output stays in the transcript.
		line: str = text.partition("\n")[0].rstrip()
		if len(line) > 100:
			line = line[:99] + "\u2026"
		self.chatStatus.config(text=line, fg=MUTED)
		if not transient:
			return

		def fade(step: int = 1) -> None:
			if step == 20:
				self.statusTimer = None
				self.chatStatus.config(text="", fg=MUTED)
				return

			channels: list[str] = []
			for index in (1, 3, 5):
				start: int = int(MUTED[index:index + 2], 16)
				end: int = int(WORKSPACE[index:index + 2], 16)
				channels.append(f"{round(start + (end - start) * step / 20):02x}")

			self.chatStatus.config(fg="#" + "".join(channels))
			self.statusTimer = self.root.after(30, fade, step + 1)

		self.statusTimer = self.root.after(5000, fade)
