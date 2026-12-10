"""Project tree, conversation navigation and drag and drop."""
import copy
import json
import os
import shutil
import sqlite3
import threading
import tkinter as tk
from collections import Counter
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from tools import _board, _notify, _plugin_ui

from chat.conversations import nowIso
from chat import recall, trajectories
from ui import lang
from core.config import CONV_DIR, UI_FONT, validComponent, writeJson
from core.server import postJson, serverReady
from ui.theme import EDGE, MUTED, PANEL, SHELL, TEXT, roundedPanel

def chatAge(conversation: dict) -> str:
	"""Time since the chat last changed, as 5s, 3m, 2h, 4d or 1mo."""
	try:
		elapsed: int = int((datetime.now() - datetime.fromisoformat(conversation["updated"])).total_seconds())
	except (KeyError, ValueError, TypeError):
		return ""
	# Each unit is a whole text with its number, so a language can put the unit where it belongs.
	for seconds, unit in ((2592000, "{0}mo"), (86400, "{0}d"), (3600, "{0}h"), (60, "{0}m"), (1, "{0}s")):
		if elapsed >= seconds:
			return lang.tr(unit).format(elapsed // seconds)
	return ""

class Sidebar:
	def buildSidebar(self, tab: ttk.Frame, panes: ttk.PanedWindow) -> None:
		sidebar: ttk.Frame = ttk.Frame(panes, padding=(9, 2, 8, 0))
		newButton: tk.Canvas = tk.Canvas(sidebar, width=232, height=34, bg=SHELL, highlightthickness=0, cursor="hand2", takefocus=True)
		newButton.pack(fill="x")

		def drawNew(event: tk.Event) -> None:
			newButton.delete("all")
			roundedPanel(newButton, 1, 1, event.width - 1, 33, 10, "#212126", "#35353c")
			newButton.create_text(18, 16, text="+", fill=TEXT, font=(UI_FONT, 13))
			newButton.create_text(34, 17, anchor="w", text="New conversation", fill=TEXT, font=(UI_FONT, 10, "bold"))

		def startConversation(event: tk.Event) -> str:
			if self.chatBusy or self.pendingSend:
				return "break"
			selection: tuple = self.chatList.selection()
			project: str = self.draftProject
			if selection:
				row: str = selection[0]
				if row.startswith("chat:"):
					row = self.chatList.parent(row)
				project = row[6:]
			self.newChat(project)
			return "break"

		newButton.bind("<Configure>", drawNew)
		for trigger in ("<Enter>", "<FocusIn>"):
			newButton.bind(trigger, lambda event: newButton.itemconfigure("outline", fill=EDGE))
		for trigger in ("<Leave>", "<FocusOut>"):
			newButton.bind(trigger, lambda event: newButton.itemconfigure("outline", fill="#212126"))
		for trigger in ("<Button-1>", "<Return>", "<space>"):
			newButton.bind(trigger, startConversation)
		entries: list[tuple] = [("\u2699", "Settings", lambda: tab.master.select(1)), ("\u229e", "Plugins", lambda: _plugin_ui.show(self))]
		# Packed from the bottom, so Install sits above Plugins until the Start Menu and desktop shortcuts exist.
		if not _notify.installed():
			entries.append(("\u2193", "Install", self.installShortcuts))
		for icon, label, command in entries:
			button: tk.Canvas = tk.Canvas(sidebar, width=232, height=34, bg=SHELL, highlightthickness=0, cursor="hand2", takefocus=True)
			button.pack(side="bottom", fill="x", pady=(10, 0) if label == "Settings" else 0)
			if label == "Install":
				self.installButton: tk.Canvas = button
			button.create_text(18, 17, text=icon, fill=TEXT, font=(UI_FONT, 12))
			button.create_text(34, 17, anchor="w", text=label, fill=TEXT, font=(UI_FONT, 10, "bold"))
			for trigger in ("<Enter>", "<FocusIn>"):
				button.bind(trigger, lambda event: event.widget.configure(bg=EDGE))
			for trigger in ("<Leave>", "<FocusOut>"):
				button.bind(trigger, lambda event: event.widget.configure(bg=SHELL))
			for trigger in ("<Button-1>", "<Return>", "<space>"):
				button.bind(trigger, lambda event, action=command: action())

		ttk.Button(sidebar, text="＋   New project", style="Nav.TButton", cursor="hand2", command=self.editProject).pack(fill="x", pady=(4, 8))
		# Filters the list below to chats whose title or messages hold the typed text.
		self.chatSearch: tk.StringVar = tk.StringVar()
		# Which projects were collapsed before the search opened them all; None while no search runs.
		self.searchClosed: set[str] | None = None
		searchBox: ttk.Entry = ttk.Entry(sidebar, textvariable=self.chatSearch, style="Sidebar.TEntry")
		searchBox.pack(fill="x", pady=(0, 8))
		searchHint: tk.Label = tk.Label(searchBox, text="Search chats", bg=ttk.Style().lookup("TEntry", "fieldbackground") or SHELL, fg=MUTED, font=(UI_FONT, 9), cursor="xterm")
		searchHint.place(x=6, rely=0.5, anchor="w")
		searchHint.bind("<Button-1>", lambda event: searchBox.focus_set())

		def searchChats(*args: str) -> None:
			if self.chatSearch.get():
				searchHint.place_forget()
			else:
				searchHint.place(x=6, rely=0.5, anchor="w")
			self.refreshList()

		self.chatSearch.trace_add("write", searchChats)
		searchBox.bind("<Escape>", lambda event: self.chatSearch.set(""))
		self.chatList: ttk.Treeview = ttk.Treeview(sidebar, columns=("age",), show="tree", selectmode="browse")
		self.chatList.column("#0", width=202, minwidth=60)
		self.chatList.tag_configure("folder", foreground=MUTED, font=(UI_FONT, 10, "bold"))
		self.chatList.tag_configure("drop", background="#294363", foreground=TEXT, font=(UI_FONT, 10, "bold"))
		self.dragScroll: str | None = None
		self.dragging: bool = False
		self.chatList.tag_configure("unread", foreground="#89b8ff")
		self.chatList.column("age", width=52, minwidth=52, stretch=False, anchor="e")
		self.chatList.pack(fill="both", expand=True)
		self.chatList.bind("<<TreeviewSelect>>", self.onSelectChat)
		self.chatList.bind("<Button-3>", self.onChatMenu)
		self.chatList.bind("<ButtonPress-1>", self.beginDrag)
		self.chatList.bind("<B1-Motion>", self.dragChat)
		self.chatList.bind("<ButtonRelease-1>", self.dropChat)
		self.chatList.bind("<Escape>", lambda event: self.dropChat(None))
		panes.add(sidebar, weight=0)

	def installShortcuts(self) -> None:
		try:
			_notify.install()
		except Exception as error:
			self.prompt("Install", lang.tr("Could not create the shortcuts: {0}").format(error))
			return
		self.installButton.destroy()
		self.showChatStatus("Daedalus is now in the Start menu and on the desktop." if os.name == "nt" else "Daedalus is now in the applications menu and on the desktop.", transient=True)

	def projectFolder(self, project: str) -> str:
		if not project or project == "Ungrouped":
			return ""
		try:
			return json.loads(Path(CONV_DIR, project, ".workspace").read_text(encoding="utf-8"))["folder"]
		except FileNotFoundError:
			return ""

	def editProject(self, previous: str = "") -> None:
		window: tk.Toplevel = self.dialog("Edit project" if previous else "New project")
		ttk.Label(window, text="Project name", foreground=MUTED).pack(anchor="w", padx=22)
		entry: ttk.Entry = ttk.Entry(window, style="Settings.TEntry", width=54)
		entry.pack(fill="x", padx=22, pady=(8, 14))
		entry.insert(0, previous)
		ttk.Label(window, text="Working folder (optional)", foreground=MUTED).pack(anchor="w", padx=22)
		row: ttk.Frame = ttk.Frame(window)
		row.pack(fill="x", padx=22, pady=8)
		location: ttk.Entry = ttk.Entry(row, style="Settings.TEntry")
		location.pack(side="left", fill="x", expand=True)
		try:
			location.insert(0, self.projectFolder(previous))
		except (OSError, ValueError, KeyError, TypeError):
			pass
		hint: ttk.Label = ttk.Label(window, text="Leave blank to use temporary storage for commands.", foreground=MUTED)
		hint.pack(anchor="w", padx=22)
		name: str = ""
		folder: str = ""

		def browse() -> None:
			selected: list[str] = self.choosePaths(False, location.get().strip().strip('"'))
			window.grab_set()
			if selected:
				location.delete(0, "end")
				location.insert(0, selected[0])
				if not entry.get().strip():
					entry.insert(0, Path(selected[0]).name)

		def accept() -> None:
			nonlocal name, folder
			folder = location.get().strip().strip('"')
			if folder:
				try:
					path: Path = Path(folder).expanduser()
					if not path.is_absolute() or not path.is_dir() or path == path.parent:
						raise ValueError
					path = path.resolve(strict=True)
					if path == path.parent:
						raise ValueError
					folder = str(path)
				except (OSError, RuntimeError, ValueError):
					hint.config(text="Choose an existing folder below a drive root.")
					return
			name = entry.get().strip()
			if not name:
				hint.config(text="Enter a project name.")
				return
			window.destroy()

		ttk.Button(row, text="Browse", style="Action.TButton", command=browse).pack(side="right", padx=(8, 0))
		bar: ttk.Frame = ttk.Frame(window)
		bar.pack(fill="x", padx=22, pady=20)
		ttk.Button(bar, text="Save" if previous else "Create", style="Apply.TButton", command=accept).pack(side="right")
		ttk.Button(bar, text="Cancel", style="Action.TButton", command=window.destroy).pack(side="right", padx=8)
		window.bind("<Return>", lambda event: accept())
		self.showDialog(window, entry)
		if not name:
			return

		names: set[str] = {"ungrouped", "memory.json"}
		for title in self.projects:
			if title != previous:
				names.add(title.casefold())

		if not validComponent(name) or name.casefold() in names:
			self.prompt("Projects", "Choose a unique, nonempty project name.")
			return

		destination: Path = Path(CONV_DIR, name)
		try:
			if previous:
				source: Path = Path(CONV_DIR, previous)
				if destination.exists() and not source.samefile(destination):
					raise FileExistsError(destination)
				if previous != name:
					source.rename(destination)
					recall.quietly(recall.renameProject, previous, name)
					self.projects[name] = self.projects.pop(previous)
				if self.draftProject == previous:
					self.draftProject = name
					self.chatTitle.config(text=name)
			else:
				destination.mkdir()
				self.projects[name] = []
		except OSError as error:
			self.prompt("Cannot save project", str(error))
			return

		self.refreshList()
		if not previous and not self.chatBusy:
			self.chatList.selection_set("group:" + name)
		self.chatList.see("group:" + name)
		try:
			writeJson(destination / ".workspace", {"folder": folder})
		except OSError as error:
			self.prompt("Cannot save working folder", str(error))
		self.refreshWorkingFolder()

	def moveChat(self, chatId: str, destination: str) -> None:
		if self.chatBusy or not self.chatList.exists("chat:" + chatId):
			return

		source: str = self.chatList.parent("chat:" + chatId)[6:]
		if source == destination:
			return

		path: Path = self.chatPath(chatId)
		target: Path = Path(CONV_DIR, destination or "Ungrouped", path.name)
		try:
			if target.exists():
				raise FileExistsError(target)
			path.rename(target)
			# The chat's images travel with it.
			if path.with_suffix(".images").is_dir():
				path.with_suffix(".images").rename(target.with_suffix(".images"))
		except OSError as error:
			self.prompt("Cannot move conversation", str(error))
			return

		if source:
			self.projects[source].remove(chatId)
		if destination:
			self.projects[destination].append(chatId)

		recall.quietly(recall.moveChat, chatId, destination or "Ungrouped")
		self.refreshList()
		self.chatList.see("chat:" + chatId)
		self.refreshWorkingFolder()

	def beginDrag(self, event: tk.Event) -> str | None:
		self.dropChat(None)
		row: str = self.chatList.identify_row(event.y)
		if row.startswith("group:"):
			if "indicator" in self.chatList.identify_element(event.x, event.y):
				self.chatList.item(row, open=not self.chatList.item(row, "open"))
			elif not self.chatBusy and not self.pendingSend:
				self.chatList.item(row, open=True)
				self.chatList.focus(row)
				self.chatList.selection_set(row)
			return "break"

		if row.startswith("chat:"):
			self.chatList.focus_set()
			self.dragRow = row
			self.dragStart = (event.x, event.y)
			# Selecting an unread chat rebuilds the tree, so wait until release.
			return "break"
		return None

	def dragChat(self, event: tk.Event) -> str:
		if not self.dragRow:
			return "break"
		if not self.dragging:
			x, y = self.dragStart
			if max(abs(event.x - x), abs(event.y - y)) < 5:
				return "break"
			self.dragging = True

		tree: ttk.Treeview = self.chatList
		if self.dragScroll:
			tree.after_cancel(self.dragScroll)
			self.dragScroll = None

		height: int = tree.winfo_height()
		row: str = ""
		if 0 <= event.x < tree.winfo_width() and 0 <= event.y < height:
			if event.type == tk.EventType.Motion and (event.y < 16 or event.y > height - 16):
				tree.yview_scroll(-1 if event.y < 16 else 1, "units")
				self.dragScroll = tree.after(120, self.dragChat, event)
			row = tree.identify_row(event.y)
			if row.startswith("chat:"):
				row = tree.parent(row)
			if row == tree.parent(self.dragRow):
				row = ""

		tree.configure(cursor="hand2" if row else "fleur")
		if self.dropRow != row:
			if self.dropRow:
				tree.item(self.dropRow, tags=("folder",))
			self.dropRow = row
			if row:
				tree.item(row, tags=("drop",))
		return "break"

	def dropChat(self, event: tk.Event | None) -> str | None:
		if not self.dragRow:
			return None
		tree: ttk.Treeview = self.chatList
		if event:
			self.dragChat(event)
		if self.dragScroll:
			tree.after_cancel(self.dragScroll)
			self.dragScroll = None

		source: str = self.dragRow
		target: str = self.dropRow
		click: bool = not self.dragging
		self.dragRow = ""
		self.dropRow = ""
		self.dragging = False
		tree.configure(cursor="")
		if target:
			tree.item(target, tags=("folder",))
		if event:
			if target:
				self.moveChat(source[5:], target[6:])
			elif click and tree.identify_row(event.y) == source:
				tree.focus(source)
				tree.selection_set(source)
		return "break"

	def markRead(self, event: tk.Event) -> None:
		if not self.unread or not self.current or not self.view.winfo_ismapped() or self.root.focus_displayof() is None:
			return

		chatId: str = self.current["id"]
		if chatId in self.unread:
			self.unread.remove(chatId)
			if not self.unread:
				self.root.title("Daedalus")

			self.refreshList()

	def refreshList(self) -> None:
		self.dropChat(None)
		closed: set[str] = set()
		for row in self.chatList.get_children():
			if not self.chatList.item(row, "open"):
				closed.add(row)

		# ponytail: reads every loaded message on each keystroke; build an index if typing lags with thousands of chats.
		query: str = self.chatSearch.get().strip().casefold()
		if query:
			# A match inside a collapsed project would stay hidden, so a search opens them all and remembers which were closed.
			if self.searchClosed is None:
				self.searchClosed = closed
			closed = set()
		elif self.searchClosed is not None:
			closed = self.searchClosed
			self.searchClosed = None

		self.chatList.delete(*self.chatList.get_children())
		parents: dict[str, str] = {}
		for name in [*self.projects, ""]:
			row: str = "group:" + name
			self.chatList.insert("", "end", iid=row, text=name or lang.tr("Ungrouped"), open=row not in closed, tags=("folder",))
			for member in self.projects.get(name, []):
				parents[member] = row

		for conversation in self.conversations:
			if query and query not in conversation["title"].casefold() and not any(isinstance(message.get("content"), str) and query in message["content"].casefold() for message in conversation["messages"]):
				continue
			age: str = chatAge(conversation)
			chatId: str = conversation["id"]
			parent: str = parents.get(chatId, "group:")
			row = "chat:" + chatId
			unread: bool = chatId in self.unread
			self.chatList.insert(parent, "end", iid=row, text=conversation["title"], values=("●" if unread else age,), tags=("unread",) if unread else ())
			if unread:
				self.chatList.set(parent, "age", "●")

			if conversation is self.current:
				self.chatList.selection_set(row)

	def refreshAges(self) -> None:
		"""Called every minute, so the ages beside chats keep counting while a long reply runs."""
		for conversation in self.conversations:
			row: str = "chat:" + conversation["id"]
			if conversation["id"] not in self.unread and self.chatList.exists(row):
				self.chatList.set(row, "age", chatAge(conversation))

	def newChat(self, project: str = "") -> None:
		if self.chatBusy:
			return
		self.draftProject = project
		self.current = {"id": datetime.now().strftime("%Y%m%d-%H%M%S-") + os.urandom(2).hex(), "title": "New chat", "created": nowIso(), "updated": nowIso(), "messages": []}
		self.restoreControls()
		self.chatList.selection_set("group:" + project)
		self.renderConversation()
		self.input.focus_set()

	def onSelectChat(self, _event: tk.Event | None) -> None:
		selection: tuple = self.chatList.selection()
		if not selection:
			return
		row: str = selection[0]
		# While a reply runs, other chats can be read but not started or changed.
		if self.chatBusy and not row.startswith("chat:"):
			return
		if row.startswith("group:"):
			if self.pendingSend:
				return
			project: str = row[6:]
			if self.current["messages"] or self.current in self.conversations:
				self.newChat(project)
			else:
				self.draftProject = project
			self.chatTitle.config(text=project or "Ungrouped")
			self.refreshWorkingFolder()
			return
		if not row.startswith("chat:"):
			return

		conversation: dict | None = self.findConversation(row[5:])
		if conversation is None:
			return

		if self.current is not conversation:
			self.current = conversation
			if not self.chatBusy:
				self.restoreControls()
		self.draftProject = ""
		self.renderConversation()
		self.markRead(_event)

	def showStatistics(self, row: str) -> None:
		group: bool = row.startswith("group:")
		if group:
			title: str = row[6:] or "Ungrouped"
			members: set[str] = {item[5:] for item in self.chatList.get_children(row)}
			chats: list[dict] = [chat for chat in self.conversations if chat["id"] in members]
		else:
			chat = self.findConversation(row[5:])
			if not chat:
				return
			title = chat["title"]
			chats = [chat]

		counts: Counter = Counter()
		for chat in chats:
			counts.update(chat.get("usage", {}))
		total: int = counts["input"] + counts["output"]
		seconds: float = round(counts["seconds"], 1)
		minutes, seconds = divmod(seconds, 60)
		hours, minutes = divmod(int(minutes), 60)
		duration: str = lang.tr("{0} s").format(f"{seconds:.1f}")
		if minutes or hours:
			duration = lang.tr("{0} min").format(minutes) + " " + duration
		if hours:
			duration = lang.tr("{0} h").format(hours) + " " + duration

		window = self.dialog("Project statistics" if group else "Conversation statistics")
		ttk.Label(window, text=title, foreground=MUTED, wraplength=380).pack(anchor="w", padx=22)
		panel = ttk.Frame(window)
		panel.pack(fill="x", padx=22, pady=16)
		panel.columnconfigure(0, weight=1)
		rows: list = []
		if group:
			rows.append(("Conversations", len(chats)))
		rows.append(("Responses", counts["runs"]))
		rows.append(("Input tokens", counts.get("input")))
		rows.append(("Output tokens", counts.get("output")))
		rows.append(("Total tokens", total if "input" in counts or "output" in counts else None))
		rows.append(("Response time", duration if counts["timed"] else None))
		for index, (label, value) in enumerate(rows):
			display: str = value if isinstance(value, str) else f"{value:,}" if value is not None else "Unavailable"
			ttk.Label(panel, text=label, foreground=MUTED).grid(row=index, column=0, sticky="w", pady=4)
			ttk.Label(panel, text=display, font=(UI_FONT, 10, "bold")).grid(row=index, column=1, sticky="e", padx=(28, 0))

		note: str = "Time includes tools and approval waits. Regenerated responses count separately."
		if counts["partial"]:
			note = lang.tr("Partial totals. Some usage was unavailable. {0}").format(note)
		ttk.Label(window, text=note, wraplength=360, foreground=MUTED).pack(anchor="w", padx=22)
		close = ttk.Button(window, text="Close", style="Action.TButton", command=window.destroy)
		close.pack(anchor="e", padx=22, pady=16)
		window.bind("<Return>", lambda event: window.destroy())
		self.showDialog(window, close)

	def showBoard(self, project: str) -> None:
		"""The project's task board: one column per state, each card with buttons to move it left or right and to remove it. The kanban tool and task_list change the same cards."""
		folder: str = self.projectFolder(project)
		if not folder:
			self.prompt("Task board", "Set a working folder for this project first, under Edit project. The board belongs to that folder.")
			return
		path: Path = Path(folder)
		window: tk.Toplevel = self.dialog(lang.tr("Task board: {0}").format(project))
		window.minsize(1100, 420)
		body: tk.Frame = tk.Frame(window, bg=SHELL, padx=18, pady=14)
		body.pack(fill="both", expand=True)
		columns: tk.Frame = tk.Frame(body, bg=SHELL)
		columns.pack(fill="both", expand=True)
		title: tk.StringVar = tk.StringVar()
		note: tk.Label = tk.Label(body, text="The model changes these cards with the kanban tool. Reopen the board to see its changes.", bg=SHELL, fg=MUTED, font=(UI_FONT, 9))

		def act(work: object) -> None:
			try:
				work()
			except (ValueError, sqlite3.Error) as error:
				note.configure(text=str(error), fg="#e0a070")
			draw()

		def draw() -> None:
			for child in columns.winfo_children():
				child.destroy()
			try:
				found: list[dict] = _board.cards(path)
			except sqlite3.Error as error:
				note.configure(text=lang.tr("Cannot read the board: {0}").format(error), fg="#e0a070")
				return
			for index, column in enumerate(_board.COLUMNS):
				held: list[dict] = [card for card in found if card["column"] == column]
				frame: tk.Frame = tk.Frame(columns, bg=PANEL, padx=10, pady=8)
				frame.grid(row=0, column=index, sticky="nsew", padx=4)
				columns.columnconfigure(index, weight=1, uniform="board")
				columns.rowconfigure(0, weight=1)
				tk.Label(frame, text=f"{column.capitalize()}  {len(held)}", bg=PANEL, fg="#aebbd3", font=(UI_FONT, 10, "bold")).pack(anchor="w", pady=(0, 6))
				# ponytail: the newest 12 cards of a column, no scrolling. Add a scrolled column when boards outgrow it.
				for card in held[-12:]:
					number: int = card["id"]
					box: tk.Frame = tk.Frame(frame, bg=SHELL, padx=8, pady=6)
					box.pack(fill="x", pady=3)
					tk.Label(box, text=f"{number}. {card['title']}", bg=SHELL, fg=TEXT, wraplength=180, justify="left").pack(anchor="w")
					comments: list[str] = card["notes"].strip().splitlines()
					detail: str = " ".join(part for part in (card["owner"], comments[-1][2:] if comments else "") if part)
					if detail:
						tk.Label(box, text=detail, bg=SHELL, fg=MUTED, font=(UI_FONT, 9), wraplength=180, justify="left").pack(anchor="w")
					buttons: tk.Frame = tk.Frame(box, bg=SHELL)
					buttons.pack(anchor="e")
					for label, target in (("\u25c0", index - 1), ("\u25b6", index + 1)):
						if 0 <= target < len(_board.COLUMNS):
							ttk.Button(buttons, text=label, width=2, style="Action.TButton", cursor="hand2", command=lambda number=number, target=target: act(lambda: _board.change(path, number, column=_board.COLUMNS[target]))).pack(side="left", padx=1)
					ttk.Button(buttons, text="\u2715", width=2, style="Action.TButton", cursor="hand2", command=lambda number=number: act(lambda: _board.change(path, number, remove=True))).pack(side="left", padx=1)
				if len(held) > 12:
					tk.Label(frame, text=f"and {len(held) - 12} older", bg=PANEL, fg=MUTED, font=(UI_FONT, 9)).pack(anchor="w")

		def addCard(event: tk.Event | None = None) -> None:
			act(lambda: _board.add(path, title.get()))
			title.set("")

		adding: tk.Frame = tk.Frame(body, bg=SHELL)
		adding.pack(fill="x", pady=(12, 4))
		entry: ttk.Entry = ttk.Entry(adding, textvariable=title, style="Settings.TEntry")
		entry.pack(side="left", fill="x", expand=True, padx=(4, 8))
		entry.bind("<Return>", addCard)
		ttk.Button(adding, text="Add card", style="Apply.TButton", cursor="hand2", command=addCard).pack(side="left", padx=(0, 4))
		note.pack(anchor="w", padx=4)
		draw()
		self.showDialog(window, entry)

	def exportTraining(self, row: str) -> None:
		"""Write the chat, or every chat of the project, to a JSONL file of user and assistant turns."""
		members: set[str] = {item[5:] for item in self.chatList.get_children(row)} if row.startswith("group:") else {row[5:]}
		chosen: str = filedialog.asksaveasfilename(parent=self.root, title="Export", defaultextension=".md", initialfile="daedalus-chats.md", filetypes=[("Markdown, to read", "*.md"), ("JSON Lines, for training", "*.jsonl")])
		if not chosen:
			return
		chats: list[dict] = [chat for chat in self.conversations if chat["id"] in members]
		training: bool = chosen.lower().endswith(".jsonl")
		try:
			written: int = trajectories.export(chats, Path(chosen)) if training else trajectories.markdown(chats, Path(chosen))
		except OSError as error:
			self.prompt("Export", lang.tr("Cannot write the file: {0}").format(error))
			return
		self.prompt("Export", lang.tr("Chats written: {0}, to {1}.").format(written, chosen) + (" " + lang.tr("Each line holds one chat's requests and replies; stopped and failed replies are left out. Saved chats keep no tool calls: switch on Settings, Generation, Training data to record those from now on.") if training else ""))

	def recapChat(self) -> None:
		"""Ask the local model what the open chat has been about and show the answer; the chat itself is not changed."""
		if self.current is None or not self.current["messages"]:
			return
		if self.chatBusy:
			self.showChatStatus("Wait for the reply to finish, then ask for the recap.", transient=True)
			return
		if not serverReady():
			self.prompt("Recap", "The recap is written by the local model, which is not running. Press Start in Settings.")
			return
		title: str = self.current["title"]
		request: list[dict] = trajectories.recapRequest(self.current)
		self.showChatStatus("Writing the recap...")

		def work() -> None:
			try:
				text: str = (postJson("/v1/chat/completions", {"messages": request, "max_tokens": 1500}, 300)["choices"][0]["message"]["content"] or "").strip() or "The model gave no recap."
			except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
				text = lang.tr("The recap failed: {0}").format(error)
			self.events.put(("recap", (title, text)))

		threading.Thread(target=work, daemon=True).start()

	def onChatMenu(self, event: tk.Event) -> None:
		row: str = self.chatList.identify_row(event.y)
		if not row:
			return

		group: bool = row.startswith("group:")
		if self.chatBusy:
			labels = ["Statistics"]
		elif group:
			labels = ["New conversation", "Statistics", "Export"]
			if row[6:]:
				labels.append("Edit project")
				labels.append("Task board")
				labels.append("Review changes")
		else:
			labels = ["Rename", "Fork", "Recap", "Move to...", "Statistics", "Export", "Delete"]
		choice: int | None = self.popup(event.x_root, event.y_root, labels)
		if choice is None:
			return
		action: str = labels[choice]
		if action == "Statistics":
			self.showStatistics(row)
			return
		if action == "Export":
			self.exportTraining(row)
			return
		if group:
			if action == "New conversation":
				self.newChat(row[6:])
			elif action == "Task board":
				self.showBoard(row[6:])
			elif action == "Review changes":
				self.reviewChanges(row[6:], event.x_root, event.y_root)
			else:
				self.editProject(row[6:])
			return

		self.chatList.selection_set(row)
		self.onSelectChat(event)
		if action == "Rename":
			self.renameChat()
		elif action == "Fork":
			self.forkChat()
		elif action == "Recap":
			self.recapChat()
		elif action == "Move to...":
			destinations: list[str] = [*self.projects, ""]
			index: int | None = self.popup(event.x_root, event.y_root, [name or "Ungrouped" for name in destinations])
			if index is not None:
				self.moveChat(row[5:], destinations[index])
		elif action == "Delete":
			self.deleteChat()

	def reviewChanges(self, project: str, x: int, y: int) -> None:
		"""Start a chat in the project that reviews its version-controlled changes and reports findings without editing anything."""
		if not self.projectFolder(project):
			self.prompt("Review changes", "Set a working folder for this project first, under Edit project. The review reads that folder's Git or SVN changes.")
			return
		if self.pendingSend or self.pendingImages or self.pendingDocuments or self.input.get("1.0", "end-1c").strip():
			self.showChatStatus("Send or clear the message in the box before starting a review.", transient=True)
			return
		scopes: list[str] = ["Uncommitted changes", "Last commit", "Against a branch..."]
		choice: int | None = self.popup(x, y, scopes)
		if choice is None:
			return
		subject: str = "the uncommitted changes in the working folder, new files included"
		if choice == 1:
			subject = "the last commit"
		elif choice == 2:
			branch: str | None = self.prompt("Review changes", "Branch or revision to compare with", "Review", "main")
			if not branch or not branch.strip():
				return
			subject = f"everything that differs from {branch.strip()}"
		self.newChat(project)
		self.current["title"] = "Review: " + scopes[choice].rstrip(".").lower()
		self.sendText(f"Review {subject}, using the version control tools. Read the changed code and what it touches before judging it. Report real problems only, most serious first: bugs, broken behavior, security holes, data loss, missing error handling and changes that do not do what they claim. For each give the file and line, what goes wrong and when, and a short fix. Leave out style and praise. Do not edit, create or delete any file and do not commit: this is a review, the findings are the result. If there are no changes, or nothing is wrong, say so in one line.")

	def forkChat(self, upTo: dict | None = None) -> None:
		"""Copy the open chat into a new one in the same project and open the copy, to try another direction while the original stays as it is. With upTo, the copy ends at that message."""
		if self.current is None or self.current not in self.conversations or self.chatBusy:
			return
		project: str = self.chatPath(self.current["id"]).parent.name
		# Found before the copy is made: the copy's messages are new objects.
		kept: int = len(self.current["messages"]) if upTo is None else next((number + 1 for number, message in enumerate(self.current["messages"]) if message is upTo), 0)
		if not kept:
			return
		fork: dict = copy.deepcopy(self.current)
		del fork["messages"][kept:]
		# The copy starts its own statistics and queue, and Telegram keeps talking to the original.
		for key in ("usage", "queued", "telegram"):
			fork.pop(key, None)
		fork.update(id=datetime.now().strftime("%Y%m%d-%H%M%S-") + os.urandom(2).hex(), title=self.current["title"] + " (fork)", created=nowIso(), updated=nowIso())
		if project in self.projects:
			self.projects[project].append(fork["id"])
		try:
			self.saveConversation(fork)
		except OSError as error:
			if project in self.projects:
				self.projects[project].remove(fork["id"])
			self.prompt("Cannot fork conversation", str(error))
			return
		self.conversations.insert(0, fork)
		self.refreshList()
		self.chatList.selection_set("chat:" + fork["id"])
		self.chatList.see("chat:" + fork["id"])
		self.onSelectChat(None)

	def renameChat(self) -> None:
		if self.current is None or self.current not in self.conversations:
			return
		title: str | None = self.prompt("Rename chat", "New name", "Rename", self.current["title"])
		if title:
			self.current["title"] = title.strip()
			self.saveConversation(self.current)
			self.refreshList()
			self.chatTitle.config(text=self.current["title"])

	def deleteChat(self) -> None:
		if self.current is None or self.current not in self.conversations or self.chatBusy:
			return
		if not self.prompt("Delete chat", lang.tr("Delete \"{0}\"? This cannot be undone.").format(self.current['title']), "Delete"):
			return
		chatId: str = self.current["id"]
		path: Path = self.chatPath(chatId)
		path.unlink()
		shutil.rmtree(path.with_suffix(".images"), ignore_errors=True)
		recall.quietly(recall.deleteChat, chatId)
		self.recalled.pop(chatId, None)
		if path.parent.name in self.projects:
			self.projects[path.parent.name].remove(chatId)

		self.conversations.remove(self.current)
		self.refreshList()
		self.newChat()
