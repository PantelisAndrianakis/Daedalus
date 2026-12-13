"""Settings pages, model selection and provider configuration."""
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, font, ttk

from urllib.parse import urlsplit

from PIL import Image, ImageTk
from tools import _plugin_turn, _remote, _skills, _logs, _mcp, coding_tools
from core import mediagen, voice
from core import server as localServer

from chat import recall, schedules
from chat.providers import apiModels, cliModels
from core.config import CLI_INSTALL, CLI_LOGIN, CLI_SHAPES, DEFAULTS, HERE, IS_WINDOWS, KV_TYPES, LOCAL_MODEL, LOCAL_PROVIDER, MEDIA_MODELS, mediaModels, sizeLabel, MODEL_REPOS, NO_MMPROJ, PRESETS, UI_FONT, saveSettings, writeJson
from core.models import ensureModel, isMmproj, lookupModel, missingModel, modelChoices, parseRepo, repoDir, repoFiles, safeFiles, splitParts
from core.embedder import EMBED_MODELS
from core.server import setPort
from core.system import SYSTEM, describeSystem, detectSystem, recommendPreset
from ui import lang
from ui.theme import MONO_FONT, MUTED, PANEL, SHELL, TEXT, WORKSPACE, roundedPanel

ALIGNMENTS: dict[str, str] = {"Left": "left", "Middle": "center", "Right": "right"}

# How the Schedule page names a task that runs outside every project.
NO_PROJECT: str = "No project"
# The voice picker's name for whichever voice the system uses when none is chosen.
DEFAULT_VOICE: str = "System default"

class SettingsPanel:
	def buildSettings(self, root: tk.Tk, style: ttk.Style, notebook: ttk.Notebook, chatTab: ttk.Frame, settingsTab: ttk.Frame) -> None:
		nav: ttk.Frame = ttk.Frame(settingsTab, padding=(12, 16))
		nav.pack(side="left", fill="y")
		ttk.Button(nav, text="←   Back to chat", style="Section.TButton", command=lambda: notebook.select(chatTab), cursor="hand2").pack(fill="x")
		ttk.Label(nav, text="Settings", font=(UI_FONT, 16, "bold")).pack(anchor="w", padx=11, pady=(25, 16))
		surface: tk.Canvas = tk.Canvas(settingsTab, bg=SHELL, highlightthickness=0)
		surface.pack(fill="both", expand=True, padx=(0, 8), pady=8)
		body: tk.Frame = tk.Frame(surface, bg=WORKSPACE)
		body.place(x=6, y=6, relwidth=1, relheight=1, width=-12, height=-12)

		def drawSettings(event: tk.Event) -> None:
			surface.delete("outline")
			roundedPanel(surface, 1, 1, event.width - 1, event.height - 1, 15, WORKSPACE, "#202024")

		surface.bind("<Configure>", drawSettings)
		header: tk.Frame = tk.Frame(body, bg=WORKSPACE)
		header.pack(fill="x", pady=(20, 12))
		heading: tk.Label = tk.Label(header, bg=WORKSPACE, fg=TEXT, font=(UI_FONT, 16, "bold"))
		heading.pack(side="left")
		ttk.Button(header, text="Apply changes", style="Apply.TButton", cursor="hand2", command=self.apply).pack(side="right")
		footer: tk.Frame = tk.Frame(body, bg=WORKSPACE)
		footer.pack(side="bottom", fill="x", pady=(8, 16))
		self.progress: ttk.Progressbar = ttk.Progressbar(footer, maximum=1000, length=1)
		self.progress.pack(fill="x", pady=(0, 10))
		for label, action in (("Stop", self.stop), ("Start", self.start)):
			ttk.Button(footer, text=label, command=action, style="Action.TButton", cursor="hand2").pack(side="right", padx=(8, 0))

		self.status: ttk.Label = ttk.Label(footer, text="Stopped", background=WORKSPACE, foreground=MUTED)
		self.status.pack(side="left", fill="x", expand=True)
		footer.bind("<Configure>", lambda event: self.status.configure(wraplength=max(120, event.width - 180)))
		canvas: tk.Canvas = tk.Canvas(body, background=WORKSPACE, highlightthickness=0)
		scroll: ttk.Scrollbar = ttk.Scrollbar(body, command=canvas.yview)
		header.pack_configure(padx=24)
		footer.pack_configure(padx=24)
		canvas.configure(yscrollcommand=scroll.set)
		canvas.pack(fill="both", expand=True)
		pages: dict[str, tk.Frame] = {}
		links: dict[str, ttk.Button] = {}
		form: int = canvas.create_window(0, 0, anchor="nw")

		def fitNotes(page: tk.Frame) -> None:
			"""Explanations wrap at the width the page has, so a wide window shows each on one line. Field titles, which are narrower, keep their own width."""
			for child in page.winfo_children():
				if child.winfo_class() in ("Label", "TLabel") and int(str(child.cget("wraplength")) or 0) >= 300:
					child.configure(wraplength=max(300, page.winfo_width() - child.winfo_x() - 30))

		def updateScroll(event: tk.Event | None = None) -> None:
			if event and event.widget is canvas:
				canvas.itemconfigure(form, width=event.width)
			width: int = canvas.winfo_width()
			height: int = canvas.winfo_height()
			contentHeight: int = canvas.bbox(form)[3]
			overflow: bool = contentHeight > height
			if overflow != bool(scroll.winfo_manager()):
				if overflow:
					scroll.pack(side="right", fill="y", before=canvas)
				else:
					scroll.pack_forget()
				right: int = 24 + scroll.winfo_reqwidth() if overflow else 24
				header.pack_configure(padx=(24, right))
				footer.pack_configure(padx=(24, right))
			canvas.configure(scrollregion=(0, 0, width, max(height, contentHeight)))
			if not overflow:
				canvas.yview_moveto(0)

		def selectPage(name: str) -> None:
			heading.configure(text=name)
			for title, link in links.items():
				link.configure(style="Selected.Action.TButton" if title == name else "Section.TButton")

			if name == "Memory":
				self.refreshMemory()
			if name == "Schedule":
				self.refreshSchedules()
			if name == "Skills":
				self.refreshSkills()
			canvas.itemconfigure(form, window=pages[name])
			updateScroll()
			canvas.yview_moveto(0)

		def scrollSettings(event: tk.Event) -> str | None:
			if canvas.winfo_ismapped() and event.widget not in (self.log, self.memoryView):
				if not scroll.winfo_manager():
					return "break"
				canvas.yview_scroll(-2 if event.delta > 0 or event.num == 4 else 2, "units")
				return "break"
			return None

		# The sections of each page by their first row, each with the outline drawn behind it.
		cards: dict[tk.Frame, dict[int, tk.Canvas | None]] = {}

		def drawCards(page: tk.Frame) -> None:
			"""Each section sits in a rounded outline, from its title down to the row before the next title. The outlines are placed behind the rows the pages already have, so no row moved."""
			rows: list[int] = sorted(cards.get(page, {}))
			for index, row in enumerate(rows):
				last: int = (rows[index + 1] if index + 1 < len(rows) else page.grid_size()[1]) - 1
				top: int = page.grid_bbox(0, row)[1] + (22 if row else 0)
				bottom: int = sum(page.grid_bbox(0, last)[1::2]) + 10
				width: int = page.winfo_width() - 20
				card: tk.Canvas | None = cards[page][row]
				if card is None:
					card = cards[page][row] = tk.Canvas(page, bg=WORKSPACE, highlightthickness=0)
					# Behind the rows; Canvas.lower moves drawn items, not the widget.
					card.tk.call("lower", card)
				# place counts from inside the page's padding (24 across, 16 down); the rows' positions count from its edge.
				card.place(x=-14, y=top - 16, width=width, height=bottom - top)
				card.delete("all")
				roundedPanel(card, 1, 1, width - 1, bottom - top - 1, 10, WORKSPACE, "#26262c")

		canvas.bind("<Configure>", updateScroll)
		for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
			root.bind(wheel, scrollSettings, add="+")

		# The list is drawn with the very font object it is measured with. Tk picks a fallback font per glyph and remembers it per font object, so a second object of the same family can pick a narrower gear than the one measured and the title shifts.
		self.navFont: font.Font = font.Font(root=root, font=(UI_FONT, 10))
		self.navLeads: dict[str, str] = {}
		navFont: font.Font = self.navFont
		style.configure("Section.TButton", font=navFont)
		hair: int = max(1, navFont.measure("\u200a"))
		for title, icon in (("Local model", "◇"), ("Server", "▤"), ("Generation", "✦"), ("Providers", "◎"), ("MCP", "⇄"), ("Memory", "❖"), ("Skills", "✎"), ("Schedule", "◷"), ("Gateway", "✉"), ("Language", "⚑"), ("System", "⚙")):
			# The icons come from different fonts and differ in width, so each is centred in the same room with hair spaces and the titles start in one line.
			room: int = max(0, 22 - navFont.measure(icon))
			before: int = round(room / 2 / hair)
			lead: str = "\u200a" * before + icon + "\u200a" * (round(room / hair) - before) + "  "
			link: ttk.Button = ttk.Button(nav, text=lead + lang.tr(title), width=17, style="Section.TButton", cursor="hand2", command=lambda name=title: selectPage(name))
			# Kept so a language switch can write the entry again.
			self.navLeads[title] = lead
			link.pack(fill="x", pady=2)
			links[title] = link
			page: tk.Frame = tk.Frame(canvas, bg=WORKSPACE, padx=24, pady=16)
			page.columnconfigure(1, weight=1)
			page.bind("<Configure>", updateScroll)
			page.bind("<Configure>", lambda event, page=page: drawCards(page), add="+")
			page.bind("<Configure>", lambda event, page=page: fitNotes(page), add="+")
			pages[title] = page

		def section(parent: tk.Frame, row: int, title: str) -> None:
			# The room above a title holds the gap between two cards and the top edge of its own.
			tk.Label(parent, text=title, bg=WORKSPACE, fg="#aebbd3", font=(UI_FONT, 10, "bold")).grid(row=row, column=0, columnspan=3, sticky="w", pady=(34 if row else 12, 8))
			cards.setdefault(parent, {})[row] = None

		def field(parent: tk.Frame, row: int, title: str, variable: tk.Variable, choices: list | tuple | None = None, readonly: bool = False) -> ttk.Entry:
			tk.Label(parent, text=title, bg=WORKSPACE, fg="#c8c8d0", anchor="w", justify="left", wraplength=162).grid(row=row, column=0, sticky="w", padx=(0, 18), pady=5)
			widget: ttk.Entry
			if choices is None:
				widget = ttk.Entry(parent, textvariable=variable, style="Settings.TEntry", width=8)
			else:
				widget = lang.Choices(parent, textvariable=variable, style="Settings.TCombobox", values=choices, state="readonly" if readonly else "normal", width=8)
				for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
					widget.bind(wheel, scrollSettings)

			widget.grid(row=row, column=1, columnspan=2, sticky="ew", pady=5)
			return widget

		def toggle(parent: tk.Frame, row: int, label: str, variable: tk.BooleanVar) -> None:
			ttk.Checkbutton(parent, text=label, variable=variable, command=self.saveFromUi, style="Settings.TCheckbutton", cursor="hand2").grid(row=row, column=0, columnspan=3, sticky="w", pady=6)

		style.configure("Settings.TCheckbutton", background=WORKSPACE, padding=4)
		style.map("Settings.TCheckbutton", background=[("active", WORKSPACE)], foreground=[("active", "#aecaff")])
		self.repo: tk.StringVar = tk.StringVar(value=self.settings["repo"])
		self.mmprojFile: tk.StringVar = tk.StringVar(value=self.settings["mmproj_file"] or NO_MMPROJ)
		self.localRoles: tk.BooleanVar = tk.BooleanVar(value=self.settings["local_roles"])
		self.loadVision: tk.BooleanVar = tk.BooleanVar(value=self.settings["load_vision"])
		self.mtp: tk.BooleanVar = tk.BooleanVar(value=self.settings["mtp"])
		self.listenModel: tk.StringVar = tk.StringVar(value=self.settings["listen_model"] if self.settings["listen_model"] in voice.LISTEN_MODELS else DEFAULTS["listen_model"] if DEFAULTS["listen_model"] in voice.LISTEN_MODELS else next(iter(voice.LISTEN_MODELS)))
		# Image and video generation pickers, keyed by mediagen kind.
		# The name from EMBED_MODELS, or the file name of a model set by hand in settings.json.
		self.embedModel: tk.StringVar = tk.StringVar(value=next((name for name, (repo, file, size) in EMBED_MODELS.items() if file == self.settings["embed_file"]), self.settings["embed_file"]))
		self.mediaModel: dict[str, tk.StringVar] = {}
		for kind in mediagen.AUTO:
			self.mediaModel[kind] = tk.StringVar(value=self.settings[kind + "_model"] if self.settings[kind + "_model"] in mediagen.choices(kind) else mediagen.AUTO[kind])
		voice.MODEL = self.listenModel.get()
		self.preset: tk.StringVar = tk.StringVar(value=self.settings["preset"] if self.settings["preset"] in PRESETS else next(iter(PRESETS)))
		self.ctx: tk.IntVar = tk.IntVar(value=self.settings["ctx"])
		self.presetArgs: tk.StringVar = tk.StringVar(value=self.settings["preset_args"])
		self.kvCache: tk.StringVar = tk.StringVar(value=self.settings["kv_cache"])
		self.port: tk.IntVar = tk.IntVar(value=self.settings["port"])
		self.threads: tk.IntVar = tk.IntVar(value=self.settings["threads"])
		self.llamaTag: tk.StringVar = tk.StringVar(value=self.settings["llama_tag"])
		self.optimizeKeep: tk.IntVar = tk.IntVar(value=self.settings["optimize_keep"])
		self.temperature: tk.DoubleVar = tk.DoubleVar(value=self.settings["temperature"])
		self.topP: tk.DoubleVar = tk.DoubleVar(value=self.settings["top_p"])
		self.topK: tk.IntVar = tk.IntVar(value=self.settings["top_k"])
		self.minP: tk.DoubleVar = tk.DoubleVar(value=self.settings["min_p"])
		self.presencePenalty: tk.DoubleVar = tk.DoubleVar(value=self.settings["presence_penalty"])
		self.loraFile: tk.StringVar = tk.StringVar(value=self.settings["lora_file"])
		self.compactAt: tk.IntVar = tk.IntVar(value=self.settings["compact_at"])
		self.extraArgs: tk.StringVar = tk.StringVar(value=self.settings["extra_args"])
		self.modelsDir: tk.StringVar = tk.StringVar(value=self.settings["models_dir"])
		self.systemPrompt: tk.StringVar = tk.StringVar(value=self.settings["system_prompt"])
		self.autoStart: tk.BooleanVar = tk.BooleanVar(value=self.settings["auto_start"])
		self.rememberChat: tk.BooleanVar = tk.BooleanVar(value=self.settings["remember_chat"])
		self.autoUpdate: tk.BooleanVar = tk.BooleanVar(value=self.settings["auto_update"])
		self.sandboxShell: tk.BooleanVar = tk.BooleanVar(value=self.settings["sandbox_shell"])
		self.memoryOn: tk.BooleanVar = tk.BooleanVar(value=self.settings["memory"])

		local: tk.Frame = pages["Local model"]
		section(local, 0, "Model source")
		self.modelsPath: Path = Path(HERE, "models", "models.json")
		self.catalog: dict = {}
		# Image, video, speech and embedding entries, kept apart from the chat models and written back with them.
		self.media: dict = {}
		self.catalogError: bool = False
		try:
			self.modelsPath.parent.mkdir(exist_ok=True)
			legacyCatalog: Path = Path(HERE, "models.json")
			if not self.modelsPath.exists() and legacyCatalog.is_file():
				legacyCatalog.rename(self.modelsPath)
			if self.modelsPath.exists():
				data: dict = json.loads(self.modelsPath.read_text(encoding="utf-8"))
				for repo, item in data.items():
					if "type" in item:
						if parseRepo(repo) != (repo, "") or item["type"] not in ("image", "video", "speech", "embedding") or not isinstance(item["name"], str):
							raise ValueError("Invalid saved model entry.")
						self.media[repo] = item
						continue
					files: dict = safeFiles(item["files"])
					if parseRepo(repo) != (repo, "") or item["model"] not in modelChoices(files) or item["vision"] not in [NO_MMPROJ] + [name for name in files if isMmproj(name)]:
						raise ValueError("Invalid saved model.")
					self.catalog[repo] = {"model": item["model"], "vision": item["vision"], "files": files}
			else:
				for repo, model in MODEL_REPOS.items():
					self.catalog[repo] = {"model": model, "vision": DEFAULTS["mmproj_file"], "files": {model: 0, DEFAULTS["mmproj_file"]: 0}}
			# A new list, or one saved before a kind of model was listed, gets the built-in ones of each missing kind, there to copy from.
			added: dict = {repo: item for repo, item in MEDIA_MODELS.items() if not any(saved["type"] == item["type"] for saved in self.media.values())}
			if added:
				self.media.update(added)
				writeJson(self.modelsPath, {**self.catalog, **self.media})
		except (OSError, ValueError, KeyError, TypeError, AttributeError):
			self.catalogError = True
			_logs.failure("daedalus", "Model catalog unavailable")

		def selectRepository(event: tk.Event) -> None:
			item: dict = self.catalog[self.repo.get()]
			self.showFiles(item["files"])
			self.modelFile.set(item["model"])
			self.mmprojFile.set(item["vision"])

		self.repoBox: ttk.Entry = field(local, 1, "Hugging Face repository", self.repo, list(self.catalog))
		self.repoBox.grid_configure(columnspan=1)
		self.repoBox.bind("<<ComboboxSelected>>", selectRepository)
		actions: ttk.Frame = ttk.Frame(local)
		actions.grid(row=4, column=0, columnspan=3, sticky="w", pady=8)
		ttk.Button(actions, text="Add model", style="Action.TButton", command=lambda: self.chooseDownload(True)).pack(side="left")
		ttk.Button(actions, text="Remove from list", style="Action.TButton", command=self.removeModel).pack(side="left", padx=8)
		ttk.Button(local, text="List files", style="Action.TButton", command=self.listFiles, cursor="hand2").grid(row=1, column=2, padx=(8, 0), sticky="ew")
		self.modelBox: ttk.Combobox = field(local, 2, "Model file", self.modelFile, [])
		self.modelBox.grid_configure(columnspan=1)
		ttk.Button(local, text="Download", style="Action.TButton", command=self.prepareModel).grid(row=2, column=2, padx=(8, 0), sticky="ew")
		field(local, 3, "Models folder", self.modelsDir).grid_configure(columnspan=1)
		ttk.Button(local, text="Browse", style="Action.TButton", command=self.browse, cursor="hand2").grid(row=3, column=2, padx=(8, 0), sticky="ew")
		field(local, 4, "LoRA adapter (optional)", self.loraFile).grid_configure(columnspan=1)

		def browseLora() -> None:
			folder: str = repoDir(self.modelsDir.get(), self.repo.get())
			path: str = filedialog.askopenfilename(parent=root, title=lang.tr("LoRA adapter (optional)"), initialdir=folder if os.path.isdir(folder) else None, filetypes=[("GGUF", "*.gguf")])
			if path:
				# A file beside the model is kept by name, so the setting survives moving the models folder.
				self.loraFile.set(os.path.basename(path) if os.path.dirname(os.path.abspath(path)) == os.path.abspath(folder) else os.path.normpath(path))

		ttk.Button(local, text="Browse", style="Action.TButton", command=browseLora, cursor="hand2").grid(row=4, column=2, padx=(8, 0), sticky="ew")
		section(local, 5, "Vision")
		self.mmprojBox: ttk.Combobox = field(local, 6, "Vision projector", self.mmprojFile, [])
		toggle(local, 7, "Load vision for image attachments", self.loadVision)
		section(local, 8, "Performance")
		presetBox: ttk.Combobox = field(local, 9, "Preset", self.preset, list(PRESETS), True)
		presetBox.bind("<<ComboboxSelected>>", lambda event: self.applyPreset(self.preset.get()))
		field(local, 10, "Context length", self.ctx)
		tk.Label(local, text="0 uses the model maximum. Auto treats this value as a minimum.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=350, justify="left").grid(row=11, column=1, columnspan=2, sticky="w")

		toggle(local, 12, "Draft with the model's MTP layer (faster when VRAM is spare)", self.mtp)
		tk.Label(local, text="Only for models with an MTP layer. It needs extra VRAM: on a full card it is slower, so lower the context if speed drops. Used at the next Start.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=13, column=1, columnspan=2, sticky="w")

		section(local, 14, "Agent turns")
		toggle(local, 15, "Let the local model take turns as planner, worker and reviewer", self.localRoles)
		tk.Label(local, text="Only the worker uses tools. Planning and review add two model calls per reply.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=16, column=1, columnspan=2, sticky="w")
		section(local, 17, "Listen")
		listenBox: ttk.Combobox = field(local, 18, "Speech model", self.listenModel, [f"{name}  ({size})" for name, (repo, revision, size) in voice.LISTEN_MODELS.items()], True)
		listenBox.grid_configure(columnspan=1)
		self.listenBox: ttk.Combobox = listenBox
		# The list shows sizes; the variable keeps only the faster-whisper name.
		listenBox.bind("<<ComboboxSelected>>", lambda event: self.listenModel.set(self.listenModel.get().split("  (")[0]) or self.refreshMediaNotes())
		ttk.Button(local, text="Download", style="Action.TButton", command=self.downloadListen).grid(row=18, column=2, padx=(8, 0), sticky="ew")
		self.listenNote: tk.Label = tk.Label(local, bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.listenNote.grid(row=19, column=1, columnspan=2, sticky="w")
		section(local, 24, "Memory")
		embedBox: ttk.Combobox = field(local, 25, "Embedding model", self.embedModel, [f"{name}  ({size})" for name, (repo, file, size) in EMBED_MODELS.items()], True)
		embedBox.grid_configure(columnspan=1)
		self.embedBox: ttk.Combobox = embedBox
		# The list shows sizes; the variable keeps only the name. Saved at once, so the embedding server switches now.
		embedBox.bind("<<ComboboxSelected>>", lambda event: self.embedModel.set(self.embedModel.get().split("  (")[0]) or self.saveFromUi() or self.refreshMediaNotes())
		ttk.Button(local, text="Download", style="Action.TButton", command=self.setupMemory).grid(row=25, column=2, padx=(8, 0), sticky="ew")
		self.embedNote: tk.Label = tk.Label(local, bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.embedNote.grid(row=26, column=1, columnspan=2, sticky="w")
		self.mediaNote: dict[str, tk.Label] = {}
		self.mediaBox: dict[str, ttk.Combobox] = {}
		for row, kind in ((18, "image"), (21, "video")):
			section(local, row, f"{kind.capitalize()} generation")
			mediaBox: ttk.Combobox = field(local, row + 1, f"{kind.capitalize()} model", self.mediaModel[kind], mediagen.choices(kind), True)
			mediaBox.grid_configure(columnspan=1)
			self.mediaBox[kind] = mediaBox
			mediaBox.bind("<<ComboboxSelected>>", lambda event: self.refreshMediaNotes())
			ttk.Button(local, text="Download", style="Action.TButton", command=lambda kind=kind: self.downloadMedia(kind)).grid(row=row + 1, column=2, padx=(8, 0), sticky="ew")
			self.mediaNote[kind] = tk.Label(local, bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
			self.mediaNote[kind].grid(row=row + 2, column=1, columnspan=2, sticky="w")
		section(local, 27, "Add a model")
		self.addKind: tk.StringVar = tk.StringVar(value="Embedding")
		self.addRepo: tk.StringVar = tk.StringVar()
		self.addName: tk.StringVar = tk.StringVar()
		self.addFile: tk.StringVar = tk.StringVar()
		field(local, 28, "Kind", self.addKind, ["Embedding", "Speech", "Image", "Video"], True)
		field(local, 29, "Hugging Face repository", self.addRepo)
		field(local, 30, "Name in the list", self.addName)
		field(local, 31, "GGUF file (embedding, when the repository has several)", self.addFile)
		addActions: tk.Frame = tk.Frame(local, bg=WORKSPACE)
		self.addFps: tk.StringVar = tk.StringVar()
		field(local, 32, "Frames per second (video, 16 when empty)", self.addFps)
		# Auto picks an image or video model only on a PC that meets both; empty means any PC.
		self.addVram: tk.StringVar = tk.StringVar()
		self.addRam: tk.StringVar = tk.StringVar()
		field(local, 33, "Minimum VRAM in GB (image, video)", self.addVram)
		field(local, 34, "Minimum RAM in GB (image, video)", self.addRam)
		addActions.grid(row=35, column=1, columnspan=2, sticky="e", pady=8)
		ttk.Button(addActions, text="Remove by name", style="Action.TButton", cursor="hand2", command=self.removeListedModel).pack(side="left", padx=(0, 8))
		ttk.Button(addActions, text="Add model", style="Apply.TButton", cursor="hand2", command=self.addModel).pack(side="left")
		self.addNote: tk.Label = tk.Label(local, text="An embedding model is one GGUF file run by llama.cpp. A speech model is a Whisper model converted for CTranslate2. An image or video model is a repository with a workflow.dgl that stable-diffusion.cpp runs on this computer, so add only repositories you trust. All are saved in models/models.json.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.addNote.grid(row=36, column=0, columnspan=3, sticky="w")
		self.refreshMediaNotes()

		server: tk.Frame = pages["Server"]
		section(server, 0, "Runtime")
		field(server, 1, "llama.cpp release", self.llamaTag)
		field(server, 2, "Port", self.port)
		field(server, 3, "CPU threads (0 for auto)", self.threads)
		field(server, 4, "KV cache", self.kvCache, KV_TYPES)
		section(server, 5, "Launch arguments")
		field(server, 6, "Preset arguments", self.presetArgs)
		field(server, 7, "Extra arguments", self.extraArgs)
		section(server, 8, "Performance testing")
		field(server, 9, "Minimum speed (% of peak)", self.optimizeKeep)
		tools: tk.Frame = tk.Frame(server, bg=WORKSPACE)
		tools.grid(row=10, column=0, columnspan=3, sticky="w", pady=12)
		for label, action in (("Benchmark", self.benchmark), ("Optimize", self.optimize), ("Open llama.cpp web UI", lambda: webbrowser.open(localServer.BASE_URL))):
			ttk.Button(tools, text=label, command=action, style="Action.TButton", cursor="hand2").pack(side="left", padx=(0, 8))
		section(server, 11, "Remote terminals")
		tk.Label(server, text=lang.tr("Systems the model may run shell commands on with run_remote, each asked for approval like a local command: another machine over SSH, a running Docker container{0}. SSH must sign in with a key, without a password prompt, to a host you have connected to once by hand.").format((lang.tr(" or a WSL distribution") if IS_WINDOWS else "")), bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=12, column=0, columnspan=3, sticky="w")
		self.remoteView: tk.Text = tk.Text(server, height=5, wrap="word", bg=PANEL, fg=TEXT, font=(UI_FONT, 10), relief="flat", bd=0, padx=12, pady=10, highlightthickness=0, cursor="arrow", state="disabled")
		self.remoteView.grid(row=13, column=0, columnspan=3, sticky="ew", pady=(8, 0))
		self.remoteView.tag_configure("muted", foreground=MUTED)
		self.remoteView.tag_configure("link", foreground="#aecaff")
		self.remoteView.tag_bind("link", "<Enter>", lambda event: self.remoteView.configure(cursor="hand2"))
		self.remoteView.tag_bind("link", "<Leave>", lambda event: self.remoteView.configure(cursor="arrow"))
		self.remoteName: tk.StringVar = tk.StringVar()
		self.remoteTarget: tk.StringVar = tk.StringVar()
		field(server, 14, "Name", self.remoteName)
		field(server, 15, "Target", self.remoteTarget)
		ttk.Button(server, text="Add terminal", style="Apply.TButton", cursor="hand2", command=self.addRemote).grid(row=16, column=2, sticky="e", pady=8)
		self.remoteNote: tk.Label = tk.Label(server, text=lang.tr("Target is one of: {0}.").format(_remote.FORMATS), bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.remoteNote.grid(row=17, column=0, columnspan=3, sticky="w")
		self.refreshRemotes()

		generation: tk.Frame = pages["Generation"]
		section(generation, 0, "Conversation")
		field(generation, 1, "System prompt", self.systemPrompt)
		field(generation, 2, "Compact at (% of context)", self.compactAt)
		section(generation, 3, "Sampling")
		field(generation, 4, "Temperature", self.temperature)
		field(generation, 5, "Top P", self.topP)
		field(generation, 6, "Top K", self.topK)
		field(generation, 7, "Min P", self.minP)
		field(generation, 8, "Presence penalty", self.presencePenalty)
		section(generation, 9, "Shell commands")
		toggle(generation, 10, "Sandbox every shell command", self.sandboxShell)
		section(generation, 12, "Training data")
		self.saveTrajectories: tk.BooleanVar = tk.BooleanVar(value=self.settings["save_trajectories"])
		toggle(generation, 13, "Save every finished local reply as a trajectory", self.saveTrajectories)
		tk.Label(generation, text="Each run is one line of projects/trajectories/<year>-<month>.jsonl: the system prompt, your request, every tool call with its result and the answer, in the chat format fine-tuning tools read. Pictures are left out. Stopped and failed replies are not kept; cloud models are not recorded. To export chats you already have, right-click a chat or project and choose Export.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=14, column=1, columnspan=2, sticky="w")
		tk.Label(generation, text="Commands can change files only in the working folder and the chat's temporary folder. Reading and the network stay open. Installs that write elsewhere fail. Cloud providers' own tools are not covered.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=11, column=0, columnspan=3, sticky="w")
		section(generation, 15, "Hooks")
		tk.Label(generation, text="Your own commands, run when something happens in a chat: before or after a tool call (PreToolUse, PostToolUse, PostToolUseFailure), when you send a message (UserPromptSubmit), when a chat starts (SessionStart), before compaction (PreCompact) and when a reply ends (Stop). Write them in hooks/hooks.json in the folder below, in the format Claude Code plugins use; commands run in Bash as you. A hook that exits with an error blocks the step. After every change to the file, press Trust: a file changed by anything else does not run.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=16, column=1, columnspan=2, sticky="w")
		self.hooksNote: tk.Label = tk.Label(generation, bg=WORKSPACE, fg=TEXT, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.hooksNote.grid(row=17, column=1, columnspan=2, sticky="w", pady=(6, 2))
		hookButtons: tk.Frame = tk.Frame(generation, bg=WORKSPACE)
		hookButtons.grid(row=18, column=1, columnspan=2, sticky="w")
		ttk.Button(hookButtons, text="Open folder", style="Action.TButton", cursor="hand2", command=self.openHooks).pack(side="left")
		ttk.Button(hookButtons, text="Trust", style="Action.TButton", cursor="hand2", command=self.trustHooks).pack(side="left", padx=6)
		self.refreshHooks()
		section(generation, 19, "Approvals")
		self.autoReview: tk.BooleanVar = tk.BooleanVar(value=self.settings["auto_review"])
		toggle(generation, 20, "Let the local model approve routine actions", self.autoReview)
		tk.Label(generation, text="In Ask first mode, each action that would ask you is first shown to the local model with your request. Routine work inside the project, such as editing files or running tests, runs without asking; deleting, installing, sending data, commits, anything outside the project and anything unclear still comes to you, with the reviewer's reason. It needs the local model running and adds a short wait per action. A model can be fooled, so this is less safe than answering yourself.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=21, column=1, columnspan=2, sticky="w")

		cloud: tk.Frame = pages["Providers"]
		section(cloud, 0, "Chat model")
		provider: tk.StringVar = tk.StringVar()

		def syncProvider(*args: str) -> None:
			model: str = self.chatModel.get()
			provider.set(LOCAL_PROVIDER if model == LOCAL_MODEL else model)
			if self.desktop and self.desktop.target:
				self.disableDesktop()
			self.permissionButton.configure(text=self.permissionLabel())

		def selectProvider(event: tk.Event) -> None:
			model: str = provider.get()
			self.chatModel.set(LOCAL_MODEL if model == LOCAL_PROVIDER else model)
			self.saveFromUi()

		self.chatModel.trace_add("write", syncProvider)
		syncProvider()
		self.chatModelBox: ttk.Combobox = field(cloud, 1, "Chat with", provider, [LOCAL_PROVIDER] + cliModels(self.settings["cli_models"]) + apiModels(self.settings), True)
		self.chatModelBox.bind("<<ComboboxSelected>>", selectProvider)
		self.cliStatus: dict[str, ttk.Label] = {}
		self.cliModelVars: dict[str, tk.StringVar] = {}
		for index, tool in enumerate(CLI_SHAPES):
			row: int = 3 + index * 3
			section(cloud, row, tool.capitalize())
			self.cliModelVars[tool] = tk.StringVar(value=self.settings["cli_models"].get(tool, "default"))
			field(cloud, row + 1, "Models", self.cliModelVars[tool])
			actions: tk.Frame = tk.Frame(cloud, bg=WORKSPACE)
			actions.grid(row=row + 2, column=0, columnspan=3, sticky="ew", pady=4)
			self.cliStatus[tool] = ttk.Label(actions, text="Installed" if shutil.which(tool) else "Not installed", background=WORKSPACE, foreground=MUTED, wraplength=220)
			self.cliStatus[tool].pack(side="left")
			ttk.Button(actions, text="Test", style="Action.TButton", command=lambda t=tool: self.cliTest(t)).pack(side="right")
			ttk.Button(actions, text="Sign in", style="Action.TButton", command=lambda t=tool: self.cliAction([t] + CLI_LOGIN[t])).pack(side="right", padx=6)
			ttk.Button(actions, text="Install", style="Action.TButton", command=lambda t=tool: self.cliAction(CLI_INSTALL[t])).pack(side="right")

		apiRow: int = 3 + len(CLI_SHAPES) * 3
		section(cloud, apiRow, "API service")
		self.apiUrl: tk.StringVar = tk.StringVar(value=self.settings["api_url"])
		self.apiKey: tk.StringVar = tk.StringVar(value=self.settings["api_key"])
		self.apiModelList: tk.StringVar = tk.StringVar(value=self.settings["api_models"])
		self.apiExtra: tk.StringVar = tk.StringVar(value=self.settings["api_extra"])
		field(cloud, apiRow + 1, "Address", self.apiUrl)
		field(cloud, apiRow + 2, "Key", self.apiKey).configure(show="\u2022")
		field(cloud, apiRow + 3, "Models", self.apiModelList)
		field(cloud, apiRow + 4, "Extra request fields (JSON, optional)", self.apiExtra)
		apiActions: tk.Frame = tk.Frame(cloud, bg=WORKSPACE)
		apiActions.grid(row=apiRow + 5, column=0, columnspan=3, sticky="ew", pady=4)
		self.cliStatus["api"] = ttk.Label(apiActions, text="", background=WORKSPACE, foreground=MUTED, wraplength=220)
		self.cliStatus["api"].pack(side="left")
		ttk.Button(apiActions, text="Test", style="Action.TButton", command=self.apiTest).pack(side="right")
		tk.Label(cloud, text="For DeepSeek and other services with an OpenAI-style API. Test lists the models your key may use. The key is kept in settings.json on this computer. Your messages, and the files and command output the tools read, are sent to the service.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=apiRow + 6, column=0, columnspan=3, sticky="w")

		mcp: tk.Frame = pages["MCP"]
		section(mcp, 0, "Servers")
		# One row per server in mcp.json, rebuilt by refreshMcp.
		self.mcpRows: tk.Frame = tk.Frame(mcp, bg=WORKSPACE)
		self.mcpRows.grid(row=1, column=0, columnspan=3, sticky="ew")
		self.mcpRows.columnconfigure(1, weight=1)
		self.mcpStatus: dict[str, str] = {}
		# Name of the server loaded into the form, "" while adding a new one.
		self.mcpEditing: str = ""
		section(mcp, 2, "Add or change a server")
		self.mcpName: tk.StringVar = tk.StringVar()
		self.mcpTarget: tk.StringVar = tk.StringVar()
		self.mcpArguments: tk.StringVar = tk.StringVar()
		self.mcpToken: tk.StringVar = tk.StringVar()
		field(mcp, 3, "Name", self.mcpName)
		field(mcp, 4, "Program path or URL", self.mcpTarget)
		field(mcp, 5, "Arguments (programs only)", self.mcpArguments)
		field(mcp, 6, "Authorization header (URLs only)", self.mcpToken).configure(show="\u2022")
		mcpActions: tk.Frame = tk.Frame(mcp, bg=WORKSPACE)
		mcpActions.grid(row=7, column=1, columnspan=2, sticky="e", pady=8)
		ttk.Button(mcpActions, text="Clear", style="Action.TButton", cursor="hand2", command=lambda: self.editMcp("")).pack(side="left", padx=(0, 8))
		ttk.Button(mcpActions, text="Save server", style="Apply.TButton", cursor="hand2", command=self.saveMcp).pack(side="left")
		self.mcpNote: tk.Label = tk.Label(mcp, text="", bg=WORKSPACE, fg="#e0a070", font=(UI_FONT, 9), wraplength=410, justify="left")
		self.mcpNote.grid(row=8, column=0, columnspan=3, sticky="w")
		tk.Label(mcp, text="A program needs its full path, for example C:/Python310/python.exe with the server script as an argument. A URL must be https; the Authorization value is usually \"Bearer\" and a token, kept as plain text in mcp.json in your home folder's .daedalus folder. Test starts the server and counts its tools. The next chat message asks once before loading them.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))
		self.refreshMcp()

		memory: tk.Frame = pages["Memory"]
		section(memory, 0, "Long-term memory")
		toggle(memory, 1, "Long-term memory", self.memoryOn)
		tk.Label(memory, text="Every chat is indexed. Saved facts, and what earlier chats hold on a request, are sent with it; with a cloud provider selected they go to that provider. After each reply the local model notes lasting facts and keeps a short wiki per project. A 640 MB model, downloaded once, runs on the CPU in about 1 GB of RAM to find memories by meaning.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=2, column=0, columnspan=3, sticky="w")
		section(memory, 3, "What it holds")
		# The wiki pages and facts of every project, read only. Filled by refreshMemory when the page opens.
		self.memoryView: tk.Text = tk.Text(memory, height=22, wrap="word", bg=PANEL, fg=TEXT, font=(UI_FONT, 10), relief="flat", bd=0, padx=12, pady=10, highlightthickness=0, cursor="arrow", state="disabled")
		self.memoryView.grid(row=4, column=0, columnspan=3, sticky="ew")
		self.memoryView.tag_configure("project", font=(UI_FONT, 12, "bold"), spacing1=12, spacing3=4)
		self.memoryView.tag_configure("title", font=(UI_FONT, 10, "bold"), spacing1=8)
		self.memoryView.tag_configure("muted", foreground=MUTED)
		# The edit and delete words after each fact.
		self.memoryView.tag_configure("link", foreground="#aecaff")
		self.memoryView.tag_bind("link", "<Enter>", lambda event: self.memoryView.configure(cursor="hand2"))
		self.memoryView.tag_bind("link", "<Leave>", lambda event: self.memoryView.configure(cursor="arrow"))
		ttk.Button(memory, text="Refresh", style="Action.TButton", cursor="hand2", command=self.refreshMemory).grid(row=5, column=2, sticky="e", pady=8)
		ttk.Button(memory, text="Purge all memories", style="Action.TButton", cursor="hand2", command=self.purgeMemory).grid(row=5, column=0, sticky="w", pady=8)
		section(memory, 6, "Change a fact")
		# Row id of the fact loaded into the field by its edit link, 0 while none is.
		self.memoryEditing: int = 0
		self.memoryFact: tk.StringVar = tk.StringVar()
		field(memory, 7, "Fact", self.memoryFact)
		memoryActions: tk.Frame = tk.Frame(memory, bg=WORKSPACE)
		memoryActions.grid(row=8, column=1, columnspan=2, sticky="e", pady=8)
		ttk.Button(memoryActions, text="Cancel", style="Action.TButton", cursor="hand2", command=lambda: self.editFact(0, "")).pack(side="left", padx=(0, 8))
		ttk.Button(memoryActions, text="Save fact", style="Apply.TButton", cursor="hand2", command=self.saveFact).pack(side="left")
		self.memoryNote: tk.Label = tk.Label(memory, text="Click edit beside a fact to change its wording.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.memoryNote.grid(row=9, column=0, columnspan=3, sticky="w")

		skills: tk.Frame = pages["Skills"]
		section(skills, 0, "Saved skills")
		tk.Label(skills, text=lang.tr("A skill is a procedure written once and followed in later chats, for a job that comes up again: how to cut a release, how you want reviews done. The names and descriptions are sent with every request and the model loads the one that fits. It can also save a skill itself after a job that worked, with your approval. Each is a SKILL.md file in {0}, the format plugin skills use.").format(str(_skills.ROOT)), bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=1, column=0, columnspan=3, sticky="w")
		self.skillView: tk.Text = tk.Text(skills, height=10, wrap="word", bg=PANEL, fg=TEXT, font=(UI_FONT, 10), relief="flat", bd=0, padx=12, pady=10, highlightthickness=0, cursor="arrow", state="disabled")
		self.skillView.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
		self.skillView.tag_configure("muted", foreground=MUTED)
		self.skillView.tag_configure("title", font=(UI_FONT, 10, "bold"))
		self.skillView.tag_configure("link", foreground="#aecaff")
		self.skillView.tag_bind("link", "<Enter>", lambda event: self.skillView.configure(cursor="hand2"))
		self.skillView.tag_bind("link", "<Leave>", lambda event: self.skillView.configure(cursor="arrow"))
		section(skills, 3, "Write or change a skill")
		self.skillName: tk.StringVar = tk.StringVar()
		self.skillDescription: tk.StringVar = tk.StringVar()
		field(skills, 4, "Name", self.skillName)
		field(skills, 5, "When to use it", self.skillDescription)
		tk.Label(skills, text="Instructions", bg=WORKSPACE, fg="#c8c8d0", anchor="w").grid(row=6, column=0, sticky="nw", padx=(0, 18), pady=5)
		self.skillBody: tk.Text = tk.Text(skills, height=14, wrap="word", bg=PANEL, fg=TEXT, insertbackground=TEXT, font=(MONO_FONT, 10), relief="flat", bd=0, padx=10, pady=8, highlightthickness=0, undo=True)
		self.skillBody.grid(row=6, column=1, columnspan=2, sticky="ew", pady=5)
		ttk.Button(skills, text="Save skill", style="Apply.TButton", cursor="hand2", command=self.saveSkill).grid(row=7, column=2, sticky="e", pady=8)
		self.skillNote: tk.Label = tk.Label(skills, text="Click edit beside a skill to load it here. Saving under an existing name replaces that skill.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.skillNote.grid(row=8, column=0, columnspan=3, sticky="w")

		gateway: tk.Frame = pages["Gateway"]
		section(gateway, 0, "Telegram")
		tk.Label(gateway, text="Message Daedalus from your phone. Create a bot with @BotFather in Telegram and paste its token here. Send /start to your bot: it answers with your chat id, which you enter below. Only the chats listed here are answered. Each request runs in a chat on this PC with that chat's usual approval rules; an approval can be answered from Telegram with yes, no or always. Requests, replies and approval texts pass through Telegram's servers. Daedalus must be open.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=1, column=0, columnspan=3, sticky="w")
		self.telegramOn: tk.BooleanVar = tk.BooleanVar(value=self.settings["telegram_on"])
		self.telegramToken: tk.StringVar = tk.StringVar(value=self.settings["telegram_token"])
		self.telegramChats: tk.StringVar = tk.StringVar(value=self.settings["telegram_chats"])
		toggle(gateway, 2, "Answer Telegram messages", self.telegramOn)
		# Kept as plain text in settings.json, like the tokens in mcp.json.
		field(gateway, 3, "Bot token", self.telegramToken).configure(show="\u2022")
		field(gateway, 4, "Allowed chat ids", self.telegramChats)
		ttk.Button(gateway, text="Apply", style="Apply.TButton", cursor="hand2", command=self.saveFromUi).grid(row=5, column=2, sticky="e", pady=8)
		self.gatewayNote: tk.Label = tk.Label(gateway, text="Off.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.gatewayNote.grid(row=6, column=0, columnspan=3, sticky="w")

		schedule: tk.Frame = pages["Schedule"]
		section(schedule, 0, "Scheduled tasks")
		tk.Label(schedule, text="A scheduled task is a request that sends itself, each run in a new chat of its project. It runs while Daedalus is open, once the window is idle and the message box is empty; a run missed while it was closed is made up once at the next start. The model can also schedule tasks when asked, with your approval.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left").grid(row=1, column=0, columnspan=3, sticky="w")
		self.scheduleView: tk.Text = tk.Text(schedule, height=12, wrap="word", bg=PANEL, fg=TEXT, font=(UI_FONT, 10), relief="flat", bd=0, padx=12, pady=10, highlightthickness=0, cursor="arrow", state="disabled")
		self.scheduleView.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
		self.scheduleView.tag_configure("muted", foreground=MUTED)
		self.scheduleView.tag_configure("link", foreground="#aecaff")
		self.scheduleView.tag_bind("link", "<Enter>", lambda event: self.scheduleView.configure(cursor="hand2"))
		self.scheduleView.tag_bind("link", "<Leave>", lambda event: self.scheduleView.configure(cursor="arrow"))
		section(schedule, 3, "Add a task")
		self.schedulePrompt: tk.StringVar = tk.StringVar()
		self.scheduleWhen: tk.StringVar = tk.StringVar()
		self.scheduleProject: tk.StringVar = tk.StringVar(value=NO_PROJECT)
		field(schedule, 4, "Request to send", self.schedulePrompt)
		field(schedule, 5, "When", self.scheduleWhen)
		self.scheduleProjects: ttk.Combobox = field(schedule, 6, "Project", self.scheduleProject, [NO_PROJECT], True)
		ttk.Button(schedule, text="Add task", style="Apply.TButton", cursor="hand2", command=self.addSchedule).grid(row=7, column=2, sticky="e", pady=8)
		self.scheduleNote: tk.Label = tk.Label(schedule, text=lang.tr("When is one of: {0}. Local time, 24 hour clock.").format(schedules.FORMATS), bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.scheduleNote.grid(row=8, column=0, columnspan=3, sticky="w")

		language: tk.Frame = pages["Language"]
		section(language, 0, "Language")
		# Name -> file name in media/lang. The texts are swapped in while the widgets are built, so a change shows after a restart.
		self.languages: dict[str, str] = lang.names()
		self.language: tk.StringVar = tk.StringVar(value=next((name for name, code in self.languages.items() if code == self.settings.get("language", "en")), "English"))
		tk.Label(language, text="Language", bg=WORKSPACE, fg="#c8c8d0", anchor="w").grid(row=1, column=0, sticky="nw", padx=(0, 18), pady=5)
		flags: tk.Frame = tk.Frame(language, bg=WORKSPACE)
		flags.grid(row=1, column=1, columnspan=2, sticky="w")
		# Tk drops an image nothing refers to, so the flags are kept here.
		self.flagImages: list[ImageTk.PhotoImage] = []
		cells: dict[str, tk.Frame] = {}

		def pickLanguage(name: str) -> None:
			self.language.set(name)
			for other, cell in cells.items():
				cell.configure(highlightbackground="#aecaff" if other == name else WORKSPACE)
			# The interface changes at once; the list entries are an icon and a title in one string, so they are written again here.
			lang.switch(self.languages[name], self.root)
			for title, lead in self.navLeads.items():
				links[title].configure(text=lead + lang.tr(title))
			if not self.chatBusy:
				self.renderConversation()
			self.saveFromUi()

		for number, (name, code) in enumerate(self.languages.items()):
			cell: tk.Frame = tk.Frame(flags, bg=WORKSPACE, highlightthickness=2, highlightbackground="#aecaff" if name == self.language.get() else WORKSPACE, cursor="hand2")
			cell.grid(row=number // 6, column=number % 6, padx=(0, 6), pady=(0, 6))
			cells[name] = cell
			try:
				# The flag sits beside the language file: media/lang/<code>.png.
				with Image.open(os.path.join(lang.LANG_DIR, code + ".png")) as source:
					self.flagImages.append(ImageTk.PhotoImage(source.convert("RGBA").resize((40, 30), Image.Resampling.LANCZOS)))
				tk.Label(cell, image=self.flagImages[-1], bg=WORKSPACE).pack(padx=6, pady=(5, 0))
			except (OSError, ValueError):
				pass
			# A language is named in its own language, whatever the interface speaks.
			tk.Label(cell, text=lang.Raw(name), bg=WORKSPACE, fg="#c8c8d0", font=(UI_FONT, 8)).pack(padx=6, pady=(1, 4))
			for part in (cell, *cell.winfo_children()):
				part.bind("<Button-1>", lambda event, name=name: pickLanguage(name))
		tk.Label(language, text="A few texts change at the next start.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 8)).grid(row=2, column=1, columnspan=2, sticky="w")
		system: tk.Frame = pages["System"]
		section(system, 0, "Startup and updates")
		toggle(system, 1, "Start the server when Daedalus opens", self.autoStart)
		toggle(system, 2, "Check for updates when Daedalus starts", self.autoUpdate)
		toggle(system, 3, "Reopen last chat on startup", self.rememberChat)
		section(system, 4, "Chat alignment")
		self.alignments: dict[str, tk.StringVar] = {}
		for row, (role, label) in enumerate((("user", "Your messages"), ("assistant", "AI replies")), start=5):
			value: str = self.settings.get(role + "_alignment", "Left")
			if value not in ALIGNMENTS:
				value = "Left"
			self.alignments[role] = tk.StringVar(value=value)
			field(system, row, label, self.alignments[role], tuple(ALIGNMENTS), True)
			self.view.tag_configure(role, justify=ALIGNMENTS[value])

		section(system, 7, "Read aloud")
		self.speakReplies: tk.BooleanVar = tk.BooleanVar(value=self.settings["speak_replies"])
		self.speakVoice: tk.StringVar = tk.StringVar(value=self.settings["speak_voice"] or DEFAULT_VOICE)
		toggle(system, 8, "Read replies aloud when they finish", self.speakReplies)
		# Filled by a "voices" event: listing the installed voices takes a moment.
		self.voiceBox: ttk.Combobox = field(system, 9, "Voice", self.speakVoice, [DEFAULT_VOICE], True)
		self.voiceBox.grid_configure(columnspan=1)
		self.voiceBox.bind("<<ComboboxSelected>>", lambda event: self.saveFromUi())
		ttk.Button(system, text="Test", style="Action.TButton", cursor="hand2", command=self.testVoice).grid(row=9, column=2, padx=(8, 0), sticky="ew")
		self.voiceNote: tk.Label = tk.Label(system, text=lang.tr("Uses the voices installed in {0}. Code blocks are named, not read. Escape, a new message or the microphone stops the reading.").format((lang.tr("Windows; add more, and other languages, in Windows Settings, Time and language, Speech") if IS_WINDOWS else lang.tr("espeak"))), bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), wraplength=410, justify="left")
		self.voiceNote.grid(row=10, column=1, columnspan=2, sticky="w")
		threading.Thread(target=lambda: self.events.put(("voices", voice.voices())), daemon=True).start()
		section(system, 11, "Hardware")
		self.systemLabel: ttk.Label = ttk.Label(system, text="Detecting...", background=WORKSPACE, foreground=MUTED, wraplength=470)
		self.systemLabel.grid(row=12, column=0, columnspan=3, sticky="ew")
		section(system, 13, "Server log")
		self.log: tk.Text = tk.Text(system, wrap="word", font=(MONO_FONT, 9), width=1, height=14, bg=PANEL, fg=MUTED, insertbackground=TEXT, bd=0, padx=12, pady=10)
		self.log.grid(row=14, column=0, columnspan=3, sticky="ew")
		if _logs.warning:
			self.write(_logs.warning)
		for errorMessage in coding_tools.ERRORS:
			_logs.failure("tools", "Plugin registration failed")
			self.write(errorMessage)

		selectPage("Local model")

	def readMcp(self) -> dict:
		"""The whole mcp.json with a mcpServers object in it, {"mcpServers": {}} when there is no file. Raises ValueError when the file cannot be understood, so a save never overwrites it."""
		config: Path = Path.home() / ".daedalus" / "mcp.json"
		if not config.is_file():
			return {"mcpServers": {}}
		try:
			document: object = json.loads(config.read_text(encoding="utf-8-sig"))
		except (OSError, ValueError) as error:
			raise ValueError(lang.tr("{0} is not readable JSON. Fix or delete it first.").format(config)) from error
		if not isinstance(document, dict) or not isinstance(document.setdefault("mcpServers", {}), dict):
			raise ValueError(lang.tr("{0} has no mcpServers object. Fix or delete it first.").format(config))
		return document

	def writeMcp(self, document: dict) -> None:
		config: Path = Path.home() / ".daedalus" / "mcp.json"
		config.parent.mkdir(exist_ok=True)
		config.write_text(json.dumps(document, indent="\t", ensure_ascii=False) + "\n", encoding="utf-8")

	def addModel(self) -> None:
		"""Look the repository up on Hugging Face, away from the window thread; onModelLookup saves the entry."""
		kind: str = self.addKind.get().lower()
		name: str = " ".join(self.addName.get().split())
		repo: str = self.addRepo.get().strip()
		taken: bool = any(item["type"] == kind and item["name"].casefold() == name.casefold() and saved != repo for saved, item in self.media.items())
		if not 1 <= len(name) <= 40 or "(" in name or taken:
			self.addNote.configure(text="Choose a name of up to 40 characters, without brackets, that the list does not have yet.", fg="#e0a070")
			return
		if repo in self.catalog or self.media.get(repo, {"type": kind})["type"] != kind:
			# ponytail: models.json is keyed by repository, so one repository is one model. A second file of the same repository needs a copy of the repository.
			self.addNote.configure(text="That repository is already listed as another kind of model.", fg="#e0a070")
			return
		fps: str = self.addFps.get().strip()
		if kind == "video" and fps and not (fps.isdigit() and 1 <= int(fps) <= 120):
			self.addNote.configure(text="Frames per second is a whole number from 1 to 120.", fg="#e0a070")
			return
		needs: dict[str, float] = {}
		if kind in ("image", "video"):
			try:
				needs = {"min_vram_gb": float(self.addVram.get().strip() or 0), "min_ram_gb": float(self.addRam.get().strip() or 0)}
			except ValueError:
				needs = {"min_vram_gb": -1}
			if not all(0 <= amount <= 1024 for amount in needs.values()):
				self.addNote.configure(text="Minimum VRAM and RAM are numbers of GB from 0 to 1024, or empty.", fg="#e0a070")
				return
		self.addNote.configure(text="Checking the repository...", fg=MUTED)
		file: str = self.addFile.get().strip()

		def work() -> None:
			try:
				self.events.put(("model_lookup", (kind, repo, name, lookupModel(kind, repo, file) | needs | ({"fps": int(fps or 16)} if kind == "video" else {}))))
			except Exception as error:
				_logs.record("daedalus", "Model lookup failed", error)
				self.events.put(("model_lookup", (kind, repo, name, str(error) or type(error).__name__)))

		threading.Thread(target=work, daemon=True).start()

	def onModelLookup(self, value: tuple) -> None:
		kind, repo, name, found = value
		if isinstance(found, str):
			self.addNote.configure(text=lang.tr("Cannot add it: {0}").format(found[:300]), fg="#e0a070")
			return
		if self.catalogError:
			self.addNote.configure(text="models.json could not be read, so nothing is saved. Fix or delete the file and restart.", fg="#e0a070")
			return
		self.media[parseRepo(repo)[0]] = {"type": kind, "name": name, **found}
		if not self.saveModelList():
			return
		self.addNote.configure(text=lang.tr("Added {0} ({1}). Pick it in the {2} model list above; it downloads on first use.").format(name, sizeLabel(found), lang.tr(kind.capitalize())), fg=MUTED)
		for variable in (self.addRepo, self.addName, self.addFile, self.addFps, self.addVram, self.addRam):
			variable.set("")

	def removeListedModel(self) -> None:
		kind: str = self.addKind.get().lower()
		name: str = " ".join(self.addName.get().split())
		repo: str | None = next((saved for saved, item in self.media.items() if item["type"] == kind and item["name"].casefold() == name.casefold()), None)
		if repo is None:
			self.addNote.configure(text="Type the name of a listed model of that kind to remove it.", fg="#e0a070")
			return
		if self.media[repo]["name"] == {"speech": self.listenModel, "embedding": self.embedModel, **self.mediaModel}[kind].get() or sum(1 for item in self.media.values() if item["type"] == kind) == 1:
			self.addNote.configure(text="That model is the one in use, or the last of its kind. Pick another first.", fg="#e0a070")
			return
		del self.media[repo]
		if self.saveModelList():
			self.addNote.configure(text=lang.tr("Removed {0} from the list. Its downloaded files stay in the models folder.").format(name), fg=MUTED)

	def saveModelList(self) -> bool:
		"""Write models.json and show its entries in the four pickers at once."""
		try:
			writeJson(self.modelsPath, {**self.catalog, **self.media})
		except OSError as error:
			self.addNote.configure(text=lang.tr("Cannot save models.json: {0}").format(error), fg="#e0a070")
			return False
		# The lists other modules read are refilled in place, so they see the change without a restart.
		voice.LISTEN_MODELS.clear()
		voice.LISTEN_MODELS.update({name: (item["repo"], item["revision"], sizeLabel(item)) for name, item in mediaModels("speech").items()})
		EMBED_MODELS.clear()
		EMBED_MODELS.update({name: (item["repo"], item["file"], sizeLabel(item)) for name, item in mediaModels("embedding").items()})
		self.listenBox["values"] = [f"{name}  ({size})" for name, (repo, revision, size) in voice.LISTEN_MODELS.items()]
		self.embedBox["values"] = [f"{name}  ({size})" for name, (repo, file, size) in EMBED_MODELS.items()]
		for kind, box in self.mediaBox.items():
			mediagen.MODELS[kind].clear()
			mediagen.MODELS[kind].update(mediaModels(kind))
			box["values"] = mediagen.choices(kind)
		self.refreshMediaNotes()
		return True

	def refreshRemotes(self) -> None:
		"""List the remote terminals, each with its test and delete links."""
		view: tk.Text = self.remoteView
		view.configure(state="normal")
		view.delete("1.0", "end")
		if not self.settings["remote_terminals"]:
			view.insert("end", lang.tr("No remote terminals."), "muted")
		for name, target in self.settings["remote_terminals"].items():
			view.insert("end", name + "  ")
			view.insert("end", target, "muted")
			# One tag per link, so the click knows its terminal.
			for word, action in (("test", self.testRemote), ("delete", self.removeRemote)):
				view.insert("end", "  ")
				view.insert("end", word, ("link", f"{word}:{name}"))
				view.tag_bind(f"{word}:{name}", "<Button-1>", lambda event, name=name, action=action: action(name))
			view.insert("end", "\n")
		view.configure(state="disabled")

	def addRemote(self) -> None:
		name: str = self.remoteName.get().strip()
		target: str = " ".join(self.remoteTarget.get().split())
		try:
			if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", name):
				raise ValueError("A name is lowercase letters, digits and hyphens, up to 32 characters.")
			_remote.prefix(target)
		except ValueError as error:
			self.remoteNote.configure(text=str(error), fg="#e0a070")
			return
		self.settings["remote_terminals"] = {**self.settings["remote_terminals"], name: target}
		saveSettings(self.settings)
		self.remoteName.set("")
		self.remoteTarget.set("")
		self.remoteNote.configure(text=lang.tr("Added {0}. Click test to check that it answers.").format(name), fg=MUTED)
		self.refreshRemotes()

	def removeRemote(self, name: str) -> None:
		self.settings["remote_terminals"] = {saved: target for saved, target in self.settings["remote_terminals"].items() if saved != name}
		saveSettings(self.settings)
		self.refreshRemotes()

	def testRemote(self, name: str) -> None:
		"""Ask the terminal who and where it is, away from the window thread."""
		target: str = self.settings["remote_terminals"][name]
		self.remoteNote.configure(text=lang.tr("Testing {0}...").format(name), fg=MUTED)

		def work() -> None:
			try:
				answer: str = _remote.run(target, "echo \"$(whoami) on $(uname -n)\"", threading.Event(), 30)
			except ValueError as error:
				answer = str(error)
			self.events.put(("remote_test", f"{name}: " + ("works, " + answer[7:].strip()[:120] if answer.startswith("Exit 0\n") else "failed. " + " ".join(answer.split())[:300])))

		threading.Thread(target=work, daemon=True).start()

	def refreshSkills(self) -> None:
		"""List the saved skills, each with its edit and delete links."""
		view: tk.Text = self.skillView
		view.configure(state="normal")
		view.delete("1.0", "end")
		found: list[tuple[str, str]] = _skills.catalog()
		if not found:
			view.insert("end", lang.tr("No skills yet. Write one below, or ask in a chat: \"save how we did this as a skill\"."), "muted")
		for name, description in found:
			view.insert("end", name, "title")
			# One tag per link, so the click knows its skill.
			for word, action in (("edit", self.editSkill), ("delete", self.deleteSkill)):
				view.insert("end", "  ")
				view.insert("end", word, ("link", f"{word}:{name}"))
				view.tag_bind(f"{word}:{name}", "<Button-1>", lambda event, name=name, action=action: action(name))
			view.insert("end", "\n" + description + "\n\n", "muted")
		view.configure(state="disabled")

	def editSkill(self, name: str) -> None:
		try:
			description, body = _skills.read(name)
		except ValueError as error:
			self.skillNote.configure(text=str(error), fg="#e0a070")
			return
		self.skillName.set(name)
		self.skillDescription.set(description)
		self.skillBody.replace("1.0", "end", body)
		self.skillNote.configure(text=lang.tr("Change {0}, then Save skill.").format(name), fg=MUTED)

	def saveSkill(self) -> None:
		name: str = self.skillName.get().strip()
		try:
			# Saving from this page is the user's own choice, so an existing name is replaced.
			_skills.save(name, self.skillDescription.get(), self.skillBody.get("1.0", "end"), True)
		except (ValueError, OSError) as error:
			self.skillNote.configure(text=str(error), fg="#e0a070")
			return
		self.skillName.set("")
		self.skillDescription.set("")
		self.skillBody.delete("1.0", "end")
		self.skillNote.configure(text=lang.tr("Saved {0}. New chats see it from their next request.").format(name), fg=MUTED)
		self.refreshSkills()

	def deleteSkill(self, name: str) -> None:
		if not self.prompt("Delete skill", lang.tr("Delete the skill {0} and every file in its folder? This cannot be undone.").format(name), "Delete"):
			return
		try:
			_skills.delete(name)
		except (ValueError, OSError) as error:
			self.skillNote.configure(text=str(error), fg="#e0a070")
		self.refreshSkills()

	def testVoice(self) -> None:
		try:
			voice.speak("This is how Daedalus reads a reply aloud.", "" if self.speakVoice.get() == DEFAULT_VOICE else self.speakVoice.get())
		except (OSError, ValueError) as error:
			self.voiceNote.configure(text=str(error), fg="#e0a070")

	def refreshSchedules(self) -> None:
		"""List the scheduled tasks, each with its pause or resume and delete links, and the projects a new one can run in."""
		self.scheduleProjects["values"] = [NO_PROJECT, *self.projects]
		view: tk.Text = self.scheduleView
		view.configure(state="normal")
		view.delete("1.0", "end")
		items: list[dict] = schedules.load()
		if not items:
			view.insert("end", lang.tr("No scheduled tasks."), "muted")
		for item in items:
			number: int = item["id"]
			view.insert("end", f"{item['when']}  ")
			view.insert("end", "{}, {}".format((lang.tr("paused") if item["paused"] else lang.tr("next {0}").format(item["next"].replace("T", " ")[:16])), (item["project"] if item["project"] in self.projects else NO_PROJECT).lower()), "muted")
			# One tag per link, so the click knows its task.
			for word in ("resume" if item["paused"] else "pause", "delete"):
				view.insert("end", "  ")
				view.insert("end", word, ("link", f"{word}{number}"))
				view.tag_bind(f"{word}{number}", "<Button-1>", lambda event, number=number, word=word: self.changeSchedule(number, word))
			view.insert("end", "\n" + " ".join(item["prompt"].split())[:300] + "\n\n")
		view.configure(state="disabled")

	def addSchedule(self) -> None:
		project: str = self.scheduleProject.get()
		try:
			schedules.add("" if project == NO_PROJECT else project, self.schedulePrompt.get(), self.scheduleWhen.get())
		except (ValueError, OSError) as error:
			self.scheduleNote.configure(text=str(error), fg="#e0a070")
			return
		self.schedulePrompt.set("")
		self.scheduleWhen.set("")
		self.scheduleNote.configure(text=lang.tr("Added. When is one of: {0}.").format(schedules.FORMATS), fg=MUTED)
		self.refreshSchedules()

	def changeSchedule(self, number: int, word: str) -> None:
		try:
			schedules.change(number, "remove" if word == "delete" else word)
		except (ValueError, OSError) as error:
			self.scheduleNote.configure(text=str(error), fg="#e0a070")
		self.refreshSchedules()

	def refreshMemory(self) -> None:
		"""Show what long-term memory holds: per project its wiki pages, then its saved and learned facts."""
		view: tk.Text = self.memoryView
		view.configure(state="normal")
		view.delete("1.0", "end")
		try:
			held: dict[str, int] = recall.counts()
			rows: list[tuple] = recall.overview()
		except sqlite3.Error as error:
			view.insert("end", lang.tr("Cannot read the memory store: {0}").format(error), "muted")
			view.configure(state="disabled")
			return
		view.insert("end", lang.tr("{0:,} pieces of chat, {1:,} facts, {2:,} wiki pages, {3:,} chat records. {4:,} can be found by meaning.\n").format(held.get('message', 0), held.get('fact', 0), held.get('wiki', 0), held.get('episode', 0), held['vectors']), "muted")
		if not rows:
			view.insert("end", lang.tr("\nNo facts or wiki pages yet. Facts are noted after replies while the local model runs; a project's wiki is written once it has four facts."), "muted")
		project: str | None = None
		for name, kind, role, text, trust, rowId in rows:
			if name != project:
				project = name
				view.insert("end", "{}\n".format((name or lang.tr("About you, in every project"))), "project")
			if kind == "wiki":
				title, _line, body = text.partition("\n")
				view.insert("end", title + "\n", "title")
				view.insert("end", body.strip() + "\n")
			elif kind == "episode":
				view.insert("end", lang.tr("Chat: {0}\n").format(role), "title")
				view.insert("end", text + "\n")
			else:
				view.insert("end", "\u2022 " + text)
				view.insert("end", (lang.tr("  saved") if role == "saved" else lang.tr("  learned, trust {0:.0%}").format(trust)), "muted")
				# One tag per link, so the click knows its fact.
				for word, action in (("edit", lambda event, rowId=rowId, text=text: self.editFact(rowId, text)), ("delete", lambda event, rowId=rowId, text=text: self.deleteFact(rowId, text))):
					view.insert("end", "  ")
					view.insert("end", word, ("link", f"{word}{rowId}"))
					view.tag_bind(f"{word}{rowId}", "<Button-1>", action)
				view.insert("end", "\n")
		view.configure(state="disabled")

	def refreshHooks(self) -> None:
		sha, events = _plugin_turn.userHooks()
		file: Path = _plugin_turn.USER_ROOT / "hooks" / "hooks.json"
		if not sha:
			self.hooksNote.configure(text=lang.tr("No hooks: {0} is missing or not valid.").format(file), fg=MUTED)
		elif sha == self.settings.get("hooks_sha", ""):
			self.hooksNote.configure(text=lang.tr("Running: {0}. {1}").format((", ".join(events) or lang.tr("the file has no hooks")), file), fg=TEXT)
		else:
			self.hooksNote.configure(text=lang.tr("Not running: the file changed since you trusted it, or was never trusted. It has hooks for {0}. {1}").format((", ".join(events) or lang.tr("nothing")), file), fg="#e0a070")

	def openHooks(self) -> None:
		"""Show the hooks folder, with an empty hooks file to start from when there is none."""
		folder: Path = _plugin_turn.USER_ROOT / "hooks"
		try:
			folder.mkdir(parents=True, exist_ok=True)
			if not (folder / "hooks.json").exists():
				(folder / "hooks.json").write_text('{\n\t"hooks": {\n\t}\n}\n', encoding="utf-8")
			if IS_WINDOWS:
				os.startfile(folder)
			else:
				subprocess.Popen(["xdg-open", str(folder)])
		except OSError as error:
			self.hooksNote.configure(text=lang.tr("Cannot open {0}: {1}").format(folder, error), fg="#e0a070")
			return
		self.refreshHooks()

	def trustHooks(self) -> None:
		sha: str = _plugin_turn.userHooks()[0]
		if not sha:
			self.refreshHooks()
			return
		self.storeControl("hooks_sha", sha)
		self.refreshHooks()

	def purgeMemory(self) -> None:
		if not self.prompt("Purge all memories", "Delete every saved fact, learned fact and wiki page of every project? This cannot be undone. Your chats are not deleted; they are indexed again so they can still be found.", "Purge"):
			return
		try:
			recall.purge()
		except sqlite3.Error as error:
			self.memoryNote.configure(text=lang.tr("Cannot purge: {0}").format(error), fg="#e0a070")
			return
		# Chats may be told again what they were given before the purge.
		self.recalled.clear()
		self.editFact(0, "")
		if self.settings["memory"]:
			for conversation in self.conversations:
				recall.quietly(recall.indexChat, conversation, self.chatPath(conversation["id"]).parent.name)
		self.refreshMemory()

	def editFact(self, rowId: int, text: str) -> None:
		"""Load a fact into the field, or clear the field with rowId 0."""
		self.memoryEditing = rowId
		self.memoryFact.set(text)
		self.memoryNote.configure(text="Change the wording, then Save fact." if rowId else "Click edit beside a fact to change its wording.", fg=MUTED)

	def saveFact(self) -> None:
		if not self.memoryEditing:
			self.memoryNote.configure(text="Click edit beside a fact first.", fg="#e0a070")
			return
		try:
			recall.editFact(self.memoryEditing, self.memoryFact.get())
		except (ValueError, sqlite3.Error) as error:
			self.memoryNote.configure(text=str(error), fg="#e0a070")
			return
		self.editFact(0, "")
		self.refreshMemory()

	def deleteFact(self, rowId: int, text: str) -> None:
		if not self.prompt("Delete fact", lang.tr("Delete \"{0}\"? This cannot be undone.").format(text), "Delete"):
			return
		recall.quietly(recall.deleteFact, rowId)
		if self.memoryEditing == rowId:
			self.editFact(0, "")
		self.refreshMemory()

	def refreshMcp(self) -> None:
		"""Redraw the server list from mcp.json."""
		for child in self.mcpRows.winfo_children():
			child.destroy()
		try:
			servers: dict = self.readMcp()["mcpServers"]
		except ValueError as error:
			self.mcpNote.configure(text=str(error))
			return
		if not servers:
			tk.Label(self.mcpRows, text="No servers yet.", bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9)).grid(row=0, column=0, sticky="w")
		for row, (name, entry) in enumerate(servers.items()):
			target: str = str(entry.get("url") or subprocess.list2cmdline([str(entry.get("command", "")), *[str(option) for option in entry.get("args") or []]])) if isinstance(entry, dict) else "Invalid entry"
			if len(target) > 60:
				target = target[:28] + "\u2026" + target[-31:]
			tk.Label(self.mcpRows, text=name, bg=WORKSPACE, fg=TEXT, font=(UI_FONT, 10, "bold")).grid(row=row * 2, column=0, sticky="w", padx=(0, 12))
			tk.Label(self.mcpRows, text=target, bg=WORKSPACE, fg="#c8c8d0", font=(UI_FONT, 9), anchor="w").grid(row=row * 2, column=1, sticky="ew")
			for column, (label, action) in enumerate((("Test", self.testMcp), ("Edit", self.editMcp), ("Remove", self.removeMcp)), start=2):
				ttk.Button(self.mcpRows, text=label, style="Tool.TButton", cursor="hand2", command=lambda action=action, name=name: action(name)).grid(row=row * 2, column=column, padx=(6, 0), pady=3)
			tk.Label(self.mcpRows, text=self.mcpStatus.get(name, ""), bg=WORKSPACE, fg=MUTED, font=(UI_FONT, 9), anchor="w", wraplength=410, justify="left").grid(row=row * 2 + 1, column=0, columnspan=5, sticky="w")

	def editMcp(self, name: str) -> None:
		"""Load a server into the form, or empty the form for ""."""
		entry: dict = {}
		if name:
			try:
				entry = self.readMcp()["mcpServers"].get(name) or {}
			except ValueError as error:
				self.mcpNote.configure(text=str(error))
				return
		self.mcpEditing = name
		self.mcpName.set(name)
		self.mcpTarget.set(str(entry.get("url") or entry.get("command") or ""))
		self.mcpArguments.set(subprocess.list2cmdline([str(option) for option in entry.get("args") or []]))
		self.mcpToken.set(str((entry.get("headers") or {}).get("Authorization", "")))
		self.mcpNote.configure(text="")

	def saveMcp(self) -> None:
		name: str = self.mcpName.get().strip()
		target: str = self.mcpTarget.get().strip()
		problem: str = ""
		entry: dict = {}
		try:
			document: dict = self.readMcp()
			servers: dict = document["mcpServers"]
			if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}", name):
				problem = "Give the server a short name of letters, digits, spaces, dots, dashes or underscores."
			elif name != self.mcpEditing and name in servers:
				problem = lang.tr("A server named {0} already exists. Use Edit to change it.").format(name)
			elif target.lower().startswith(("http://", "https://")):
				host: str | None = urlsplit(target).hostname
				if not host or (target.lower().startswith("http://") and host not in ("localhost", "127.0.0.1", "::1")):
					problem = "Use an https URL. Plain http is accepted for localhost only."
				# Other headers of an edited server stay; only Authorization is edited here.
				headers: dict = {key: value for key, value in ((servers.get(self.mcpEditing) or {}).get("headers") or {}).items() if key != "Authorization"}
				if self.mcpToken.get().strip():
					headers["Authorization"] = self.mcpToken.get().strip()
				entry = {"url": target} | ({"headers": headers} if headers else {})
			elif not Path(target).is_absolute() or not Path(target).is_file():
				problem = "Enter the full path of an existing program, or an https URL."
			else:
				# Backslashes are doubled first so Windows paths survive the quote-aware split.
				entry = {"command": target, "args": shlex.split(self.mcpArguments.get().replace("\\", "\\\\"))}
			if not problem:
				if self.mcpEditing and self.mcpEditing != name:
					self.mcpStatus.pop(self.mcpEditing, None)
					# Rebuilt so a renamed server keeps its place in the list.
					document["mcpServers"] = {(name if key == self.mcpEditing else key): value for key, value in servers.items()}
				document["mcpServers"][name] = entry
				self.writeMcp(document)
		except (OSError, ValueError) as error:
			problem = str(error)
		if problem:
			self.mcpNote.configure(text=problem)
			return
		self.mcpStatus[name] = "Saved. Press Test to check it."
		self.editMcp("")
		self.refreshMcp()

	def removeMcp(self, name: str) -> None:
		if not self.prompt("Remove MCP server", lang.tr("Remove {0} from mcp.json? Its tools leave the next chat message.").format(name), "Remove"):
			return
		try:
			document: dict = self.readMcp()
			document["mcpServers"].pop(name, None)
			self.writeMcp(document)
		except (OSError, ValueError) as error:
			self.mcpNote.configure(text=str(error))
			return
		self.mcpStatus.pop(name, None)
		if self.mcpEditing == name:
			self.editMcp("")
		self.refreshMcp()

	def testMcp(self, name: str) -> None:
		"""Start the server away from the window thread and report how many tools it lists."""
		self.mcpStatus[name] = "Testing..."
		self.refreshMcp()

		def work() -> None:
			try:
				tools: list = json.loads(_mcp.request({"server": name}, threading.Event()))["tools"]
				self.events.put(("mcp_test", (name, lang.tr("Works. Tools: {0}. {1}").format(len(tools), ", ".join(str(tool.get("name")) for tool in tools[:8]) + (" " + lang.tr("and more") if len(tools) > 8 else "")))))
			except Exception as error:
				_logs.record("tools", "MCP server test failed", error)
				self.events.put(("mcp_test", (name, lang.tr("Failed: {0}").format((str(error) or type(error).__name__)[:200]))))

		threading.Thread(target=work, daemon=True).start()

	def detect(self) -> None:
		modelsDir: str = self.modelsDir.get()
		threading.Thread(target=lambda: self.events.put(("system", detectSystem(modelsDir))), daemon=True).start()

	def showSystem(self, info: dict) -> None:
		SYSTEM.update(info)
		self.refreshMediaNotes()
		lines: list[str] = describeSystem(info)
		self.systemLabel.config(text=lines[0].removeprefix("System: "))
		for line in lines:
			self.write(line)
		recommended: str = recommendPreset(info)
		if self.firstRun and recommended in PRESETS:
			self.applyPreset(recommended)
		if self.autoStart.get():
			self.start()

	def refreshMediaNotes(self) -> None:
		"""Under the Listen, Image and Video pickers: whether the choice is downloaded, and what Auto resolves to on this PC."""
		voice.MODEL = self.listenModel.get()
		self.embedNote.config(text=lang.tr("{0} Finds memories by meaning, on the CPU. A bigger model finds more and needs more RAM. Changing it embeds every memory again.").format((lang.tr("Downloaded.") if self.embedder.modelPath().is_file() else lang.tr("Not downloaded yet."))))
		self.listenNote.config(text=lang.tr("{0} Speech models run on the CPU; larger ones are more accurate and slower.").format((lang.tr("Downloaded.") if voice.installed() and voice.modelReady() else lang.tr("Not downloaded yet. The mic button offers the download too."))))
		for kind, note in self.mediaNote.items():
			setting: str = self.mediaModel[kind].get()
			label: str | None = mediagen.choose(kind, setting, SYSTEM)
			if setting == mediagen.OFF:
				text: str = lang.tr("The generate_{0} tool is turned off.").format(kind)
			elif not SYSTEM:
				text = "Checking the hardware..."
			elif label is None:
				text = lang.tr("{0} generation needs an NVIDIA GPU.").format(lang.tr(kind.capitalize()))
			else:
				text = lang.tr("Uses {0}. {1} The local chat model is unloaded while a {2} is made.").format(label, (lang.tr("Downloaded.") if mediagen.ready(kind, label) else lang.tr("Not downloaded yet; the first {0} request offers the download.").format(lang.tr(kind))), lang.tr(kind))
			note.config(text=text)

	def downloadListen(self) -> None:
		self.saveFromUi()
		if voice.installed() and voice.modelReady():
			self.showChatStatus(lang.tr("The {0} speech model is already downloaded.").format(voice.MODEL), transient=True)
			return
		self.setupVoice()
		self.refreshMediaNotes()

	def downloadMedia(self, kind: str) -> None:
		self.saveFromUi()
		label: str | None = mediagen.choose(kind, self.mediaModel[kind].get(), SYSTEM)
		if label is None:
			self.prompt(f"{kind.capitalize()} generation", lang.tr("Choose a {0} model and make sure an NVIDIA GPU is present.").format(lang.tr(kind)))
			return
		if mediagen.ready(kind, label):
			self.showChatStatus(lang.tr("{0} is already downloaded.").format(label), transient=True)
			return
		self.setupMedia(kind, label, lambda completed: self.refreshMediaNotes())

	def browse(self) -> None:
		paths: list[str] = self.choosePaths(False)
		if paths:
			self.modelsDir.set(paths[0])

	def write(self, text: str) -> None:
		self.log.insert("end", text.rstrip() + "\n")
		self.log.see("end")

	def showProgress(self, value: tuple) -> None:
		"""Download progress on both tabs; the Chat tab bar appears only while a file downloads."""
		done: int = value[0]
		total: int = value[1]
		speed: float = value[2]
		fraction: float = done / total if total else 0.0
		self.progress["value"] = 1000 * fraction
		self.chatProgress["value"] = 1000 * fraction
		if fraction >= 1.0:
			text: str = lang.tr("Downloaded {0}").format(value[3])
			self.chatProgress.pack_forget()
		else:
			text = lang.tr("Downloading {0}: {1:.2f} / {2:.2f} GB ({3:.0f}%), {4:.1f} MB/s, {5:.0f} min left").format(value[3], done / 1e9, total / 1e9, 100 * fraction, speed / 1e6, ((total - done) / speed if speed > 0 else 0) / 60)
			if not self.chatProgress.winfo_ismapped():
				self.chatProgress.pack(fill="x", pady=(2, 0))
		self.status.config(text=text)
		self.showChatStatus(text)

	def updateCatalog(self, catalog: dict) -> None:
		if self.catalogError:
			raise ValueError("Check models/models.json before editing the saved list. Its contents have been preserved.")
		writeJson(self.modelsPath, {**catalog, **self.media})
		self.catalog = catalog
		self.repoBox["values"] = list(catalog)

	def removeModel(self) -> None:
		repo: str = self.repo.get().strip()
		if repo not in self.catalog:
			self.prompt("Remove model", "Select a saved repository first.")
			return
		if self.prompt("Remove model", lang.tr("Remove {0} from the list? Downloaded files and the active configuration stay in place.").format(repo), "Remove"):
			try:
				self.updateCatalog({key: item for key, item in self.catalog.items() if key != repo})
			except (OSError, ValueError) as error:
				self.prompt("Cannot update model list", str(error))

	def prepareModel(self, action: Callable[[], None] | None = None, restart: bool = False) -> None:
		if self.busy:
			self.write("Busy, wait for the current task.")
			return

		self.saveFromUi()
		files: dict[str, int] | None = None
		if action is None or missingModel(self.settings):
			files = self.chooseDownload()
			if files is None:
				self.showChatStatus("Model download cancelled.")
				return
			self.saveFromUi()

		settings: dict = self.settings.copy()
		if restart:
			self.stop()

		def prepare() -> None:
			ensureModel(settings, self.events, files)
			if action is None:
				self.events.put(("status", "Model ready. Press Start to load it."))
				return
			if any(self.settings[key] != settings[key] for key in ("repo", "model_file", "models_dir", "mmproj_file", "load_vision")):
				self.events.put(("status", "Model selection changed. Press Start again."))
				return
			action()

		self.runTask(prepare)

	def listFiles(self) -> None:
		try:
			repo, preferred = parseRepo(self.repo.get())
		except ValueError as error:
			self.prompt("Model repository", str(error))
			return
		self.repo.set(repo)
		self.runTask(lambda: self.events.put(("files", (repo, preferred, repoFiles(repo)))))

	def showFiles(self, files: dict[str, int]) -> None:
		models: list[str] = modelChoices(files)
		projectors: list[str] = [name for name in sorted(files) if isMmproj(name)]
		self.modelBox["values"] = models
		self.mmprojBox["values"] = [NO_MMPROJ] + projectors
		if self.modelFile.get() not in models and models:
			self.modelFile.set(models[0])
		if self.mmprojFile.get() not in projectors:
			self.mmprojFile.set(projectors[0] if projectors else NO_MMPROJ)
		for name in models:
			self.write(f"{name}  {sum(files.get(p, 0) for p in splitParts(name)) / 1e9:.1f} GB")
		self.write(lang.tr("{0} model files, {1} projectors").format(len(models), len(projectors)))

	def saveFromUi(self) -> None:
		try:
			repo, preferred = parseRepo(self.repo.get())
			self.repo.set(repo)
			if preferred:
				self.modelFile.set(preferred)
		except ValueError as error:
			self.repo.set(self.settings["repo"])
			self.modelFile.set(self.settings["model_file"])
			self.mmprojFile.set(self.settings["mmproj_file"] or NO_MMPROJ)
			self.prompt("Previous model restored", str(error))

		mmproj: str = self.mmprojFile.get().strip()
		remember: bool = self.rememberChat.get()
		state: str = self.root.state()
		if self.root.attributes("-fullscreen"):
			state = "fullscreen"
		elif state in ("iconic", "withdrawn"):
			state = self.settings["window_state"]
		elif not IS_WINDOWS and self.root.attributes("-zoomed"):
			state = "zoomed"

		memoryWas: bool = self.settings["memory"]
		gatewayWas: tuple = (self.settings["telegram_on"], self.settings["telegram_token"], self.settings["telegram_chats"])
		embedWas: str = self.settings["embed_file"]
		embedRepo, embedFile, _embedSize = EMBED_MODELS.get(self.embedModel.get(), (self.settings["embed_repo"], embedWas, ""))
		self.settings = {
			"window_state": state,
			"remember_chat": remember,
			"remote_terminals": self.settings["remote_terminals"],
			"save_trajectories": self.saveTrajectories.get(),
			"hooks_sha": self.settings.get("hooks_sha", ""),
			"auto_review": self.autoReview.get(),
			"telegram_on": self.telegramOn.get(),
			"telegram_token": self.telegramToken.get().strip(),
			"telegram_chats": self.telegramChats.get().strip(),
			"autonomous": self.autonomous,
			"desktop_full": self.settings["desktop_full"] is True,
			"goal_enabled": self.settings["goal_enabled"] is True,
			"last_chat": self.current["id"] if remember and self.current and self.current["messages"] else "",
			"repo": self.repo.get().strip(),
			"model_file": self.modelFile.get().strip(),
			"mmproj_file": "" if mmproj == NO_MMPROJ else mmproj,
			"models_dir": self.modelsDir.get(),
			"preset": self.preset.get(),
			"ctx": int(self.ctx.get()),
			"preset_args": self.presetArgs.get().strip(),
			"kv_cache": self.kvCache.get().strip(),
			"port": int(self.port.get()),
			"threads": int(self.threads.get()),
			"temperature": float(self.temperature.get()),
			"top_p": float(self.topP.get()),
			"top_k": int(self.topK.get()),
			"min_p": float(self.minP.get()),
			"presence_penalty": float(self.presencePenalty.get()),
			"lora_file": self.loraFile.get().strip(),
			"optimize_keep": int(self.optimizeKeep.get()),
			"compact_at": int(self.compactAt.get()),
			"llama_tag": self.llamaTag.get().strip(),
			"last_good_llama": self.settings.get("last_good_llama", ""),
			"extra_args": self.extraArgs.get(),
			"system_prompt": self.systemPrompt.get(),
			"auto_start": self.autoStart.get(),
			"auto_update": self.autoUpdate.get(),
			"language": self.languages.get(self.language.get(), "en"),
			"sandbox_shell": self.sandboxShell.get(),
			"memory": self.memoryOn.get(),
			"embed_repo": embedRepo,
			"embed_file": embedFile,
			"embed_declined": self.settings["embed_declined"] and memoryWas and self.memoryOn.get() and embedFile == embedWas,
			"show_thinking": self.showThinking.get(),
			"chat_model": self.chatModel.get(),
			"cli_models": {tool: variable.get().strip() for tool, variable in self.cliModelVars.items()},
			"api_url": self.apiUrl.get().strip(),
			"api_key": self.apiKey.get().strip(),
			"api_models": self.apiModelList.get().strip(),
			"api_extra": self.apiExtra.get().strip(),
			"load_vision": self.loadVision.get(),
			"mtp": self.mtp.get(),
			"local_roles": self.localRoles.get(),
			"listen_model": self.listenModel.get(),
			"speak_replies": self.speakReplies.get(),
			"speak_voice": "" if self.speakVoice.get() == DEFAULT_VOICE else self.speakVoice.get(),
			"image_model": self.mediaModel["image"].get(),
			"video_model": self.mediaModel["video"].get(),
		}
		voice.MODEL = self.settings["listen_model"]
		for role, alignment in self.alignments.items():
			value: str = alignment.get()
			self.settings[role + "_alignment"] = value
			self.view.tag_configure(role, justify=ALIGNMENTS[value])
		saveSettings(self.settings)
		if gatewayWas != (self.settings["telegram_on"], self.settings["telegram_token"], self.settings["telegram_chats"]):
			self.startGateway()
		if self.settings["memory"] and (not memoryWas or embedFile != embedWas):
			# Another model: the server is started again with it, and offers the download when it is missing.
			self.embedder.stop()
			self.startMemory()
		elif memoryWas and not self.settings["memory"]:
			self.embedder.stop()
		setPort(self.settings["port"])
		self.chatModelBox["values"] = [LOCAL_PROVIDER] + cliModels(self.settings["cli_models"]) + apiModels(self.settings)

	def applyPreset(self, name: str) -> None:
		"""Fill the preset, its context and its llama-server args; the args stay editable."""
		self.preset.set(name)
		self.ctx.set(PRESETS[name][1])
		self.presetArgs.set(" ".join(PRESETS[name][0]))
