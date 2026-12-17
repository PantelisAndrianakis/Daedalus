"""Dark prompts, menus, file selection and tool review."""
import ctypes
import queue
import re
import threading
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog, ttk

from tools import coding_tools
from core import voice

from ui import lang
from core.config import HERE, IMAGE_PATTERNS, IS_WINDOWS, LOCAL_MODEL, NO_MMPROJ, UI_FONT
from core.models import isMmproj, modelChoices, parseRepo, repoDir, repoFiles, safeFiles, splitParts
from ui.theme import EDGE, MONO_FONT, MUTED, PANEL, SHELL, TEXT, WORKSPACE

class Dialogs:
	def dialog(self, title: str) -> tk.Toplevel:
		window: tk.Toplevel = tk.Toplevel(self.root, background=SHELL)
		window.withdraw()
		window.title(title)
		window.transient(self.root)
		window.bind("<Escape>", lambda event: window.destroy())
		return window

	def showDialog(self, window: tk.Toplevel, focus: tk.Widget) -> None:
		window.update_idletasks()
		x: int = self.root.winfo_rootx() + (self.root.winfo_width() - window.winfo_reqwidth()) // 2
		y: int = self.root.winfo_rooty() + (self.root.winfo_height() - window.winfo_reqheight()) // 2
		window.geometry(f"+{x}+{y}")
		window.deiconify()
		window.wait_visibility()
		window.grab_set()
		focus.focus_set()
		window.wait_window()

	def prompt(self, title: str, message: str, action: str = "", initial: str | None = None) -> str | None:
		window: tk.Toplevel = self.dialog(title)
		result: str | None = None
		ttk.Label(window, text=message, wraplength=440, justify="left", foreground=MUTED).pack(anchor="w", padx=22)
		entry: ttk.Entry | None = None
		if initial is not None:
			entry = ttk.Entry(window, style="Settings.TEntry", width=42)
			entry.pack(fill="x", padx=22, pady=(8, 0))
			entry.insert(0, initial)
			entry.selection_range(0, "end")

		def accept() -> None:
			nonlocal result
			result = entry.get() if entry is not None else action
			window.destroy()

		bar: ttk.Frame = ttk.Frame(window)
		bar.pack(fill="x", padx=22, pady=20)
		primary: ttk.Button = ttk.Button(bar, text=action or "OK", style="Apply.TButton", command=accept)
		primary.pack(side="right")
		focus: tk.Widget = primary
		if action:
			cancel: ttk.Button = ttk.Button(bar, text="Cancel", style="Action.TButton", command=window.destroy)
			cancel.pack(side="right", padx=8)
			focus = cancel

		if entry is not None:
			entry.bind("<Return>", lambda event: accept())
			focus = entry

		self.showDialog(window, focus)
		return result

	def choosePaths(self, images: bool, workspace: str | None = None) -> list[str]:
		parent: tk.Misc = self.root.grab_current() or self.root
		title: str = "Models folder" if workspace is None else "Working folder"
		if images:
			title = "Attach images"

		# Tk continues processing timers inside the Windows common dialog loop.
		def centerPicker() -> None:
			nonlocal timer
			user = ctypes.windll.user32
			user.GetActiveWindow.restype = wintypes.HWND
			user.GetAncestor.restype = wintypes.HWND
			user.GetWindow.restype = wintypes.HWND
			active = user.GetActiveWindow()
			owner = user.GetAncestor(wintypes.HWND(parent.winfo_id()), 2)
			name = ctypes.create_unicode_buffer(64)
			user.GetWindowTextW(wintypes.HWND(active), name, len(name))
			if not active or name.value != title or not user.IsWindowVisible(wintypes.HWND(active)) or user.GetWindow(wintypes.HWND(active), 4) != owner:
				timer = self.root.after(40, centerPicker)
				return

			class MonitorInfo(ctypes.Structure):
				_fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

			main = wintypes.HWND(user.GetAncestor(wintypes.HWND(self.root.winfo_id()), 2))
			picker = wintypes.HWND(active)
			user.MonitorFromWindow.restype = wintypes.HANDLE
			monitor = wintypes.HANDLE(user.MonitorFromWindow(main, 2))
			info = MonitorInfo()
			info.size = ctypes.sizeof(info)
			frame = wintypes.RECT()
			bounds = wintypes.RECT()
			if not user.GetMonitorInfoW(monitor, ctypes.byref(info)) or not user.GetWindowRect(main, ctypes.byref(frame)) or not user.GetWindowRect(picker, ctypes.byref(bounds)):
				return
			width: int = bounds.right - bounds.left
			height: int = bounds.bottom - bounds.top
			x: int = max(info.work.left, min((frame.left + frame.right - width) // 2, info.work.right - width))
			y: int = max(info.work.top, min((frame.top + frame.bottom - height) // 2, info.work.bottom - height))
			user.SetWindowPos(picker, None, x, y, 0, 0, 0x0015)  # Keep the native size, stacking order and focus.

		timer: str | None = self.root.after(40, centerPicker) if IS_WINDOWS else None
		try:
			if images:
				files: tuple = filedialog.askopenfilenames(parent=parent, title=title, filetypes=[("Images", IMAGE_PATTERNS)])
				return [str(Path(file)) for file in files]

			folder: Path = Path(HERE, self.modelsDir.get()) if workspace is None else Path(workspace or Path.home()).expanduser()
			selected: str = filedialog.askdirectory(parent=parent, title=title, initialdir=str(folder if folder.is_dir() else Path.home()), mustexist=True)
			if not selected:
				return []
			return [str(Path(selected))]
		finally:
			if timer:
				self.root.after_cancel(timer)

	def popup(self, x: int, y: int, labels: list[str], selected: int = 0) -> int | None:
		window: tk.Toplevel = tk.Toplevel(self.root, background=EDGE)
		window.withdraw()
		window.overrideredirect(True)
		window.transient(self.root)
		result: int | None = None
		items: tk.Listbox = tk.Listbox(window, bg=PANEL, fg=TEXT, font=(UI_FONT, 10), bd=0, highlightthickness=0, selectbackground="#364963", selectforeground=TEXT, activestyle="none", exportselection=False, width=0, height=min(14, len(labels)))
		if len(labels) > 14:
			scroll: ttk.Scrollbar = ttk.Scrollbar(window, command=items.yview)
			scroll.pack(side="right", fill="y")
			items.configure(yscrollcommand=scroll.set)
		items.pack(padx=1, pady=1)
		for label in labels:
			# Entries are chosen by position, so showing them in the chosen language changes nothing for the caller.
			items.insert("end", "  " + lang.tr(label) + "    ")

		items.selection_set(selected)
		items.activate(selected)
		items.see(selected)

		def select(event: tk.Event) -> None:
			nonlocal result
			if event.widget is items:
				result = items.index("active") if event.keysym == "Return" else items.nearest(event.y)
			window.destroy()

		window.bind("<Escape>", lambda event: window.destroy())
		window.bind("<Button-1>", lambda event: window.destroy() if event.widget is window else None)
		items.bind("<ButtonRelease-1>", select)
		items.bind("<Return>", select)
		window.update_idletasks()
		if y + window.winfo_reqheight() > self.root.winfo_rooty() + self.root.winfo_height():
			y -= window.winfo_reqheight()
		x = min(x, self.root.winfo_rootx() + self.root.winfo_width() - window.winfo_reqwidth())
		window.geometry(f"+{x}+{y}")
		window.deiconify()
		window.wait_visibility()
		window.grab_set()
		items.focus_force()
		window.wait_window()
		return result

	def reviewTool(self, request: tuple) -> None:
		name, detail, decision, team = request[:4]
		review: dict = request[4] if len(request) > 4 else {}
		if self.team is not team or self.stopEvent.is_set() or not self.chatBusy:
			decision.put(False)
			return

		if name == "ask_user":
			question, options, multiple = detail
			window = self.dialog("Choose answers" if multiple else "Choose an answer")
			self.reviewWindow = window
			ttk.Label(window, text=question, wraplength=480, justify="left").pack(fill="x", padx=22)
			choices = tk.Listbox(window, selectmode="multiple" if multiple else "browse", exportselection=False, height=min(9, len(options)), width=58, font=(UI_FONT, 10), bg=PANEL, fg=TEXT, selectbackground="#364963", selectforeground=TEXT, bd=0, highlightthickness=0, activestyle="dotbox")
			choices.insert("end", *options)
			choices.pack(fill="x", padx=22, pady=(12, 0))
			scroll = ttk.Scrollbar(window, orient="horizontal", command=choices.xview)
			choices.configure(xscrollcommand=scroll.set)
			scroll.pack(fill="x", padx=22)
			ttk.Label(window, text="Other answer" if multiple else "Or type your own answer", foreground=MUTED).pack(anchor="w", padx=22, pady=(10, 4))
			other = ttk.Entry(window, style="Settings.TEntry")
			other.pack(fill="x", padx=22)
			ttk.Label(window, text="Your answer goes to the selected model.", foreground=MUTED).pack(anchor="w", padx=22, pady=(8, 0))
			bar = ttk.Frame(window)
			bar.pack(fill="x", padx=22, pady=16)

			def submit() -> None:
				answers: list[str] = [options[i] for i in choices.curselection()]
				custom: str = other.get().strip()
				if custom:
					if not multiple:
						answers.clear()
					answers.append(custom)
				if not answers:
					window.bell()
					return
				self.reviewWindow = None
				decision.put(answers)
				window.destroy()

			def dismiss(event: tk.Event) -> None:
				if event.widget is window and self.reviewWindow is window:
					self.reviewWindow = None
					if not self.stopEvent.is_set():
						decision.put(False)

			window.bind("<Destroy>", dismiss)
			window.bind("<Return>", lambda event: submit())
			ttk.Button(bar, text="Submit", style="Apply.TButton", command=submit).pack(side="right")
			ttk.Button(bar, text="Cancel", style="Action.TButton", command=window.destroy).pack(side="right", padx=8)
			window.update_idletasks()
			x: int = self.root.winfo_rootx() + (self.root.winfo_width() - window.winfo_reqwidth()) // 2
			y: int = self.root.winfo_rooty() + (self.root.winfo_height() - window.winfo_reqheight()) // 2
			window.geometry(f"+{x}+{y}")
			window.deiconify()
			window.grab_set()
			choices.focus_force()
			return

		window: tk.Toplevel = tk.Toplevel(self.root, background=SHELL)
		self.reviewWindow = window
		window.title("Daedalus · Review action")
		window.transient(self.root)
		width: int = 720
		height: int = 660 if review.get("image") else 420
		x: int = self.root.winfo_x() + (self.root.winfo_width() - width) // 2
		y: int = self.root.winfo_y() + (self.root.winfo_height() - height) // 2
		window.geometry(f"{width}x{height}+{x}+{y}")
		window.minsize(420, 240)
		ttk.Label(window, text=name.replace("_", " ").capitalize(), font=(UI_FONT, 14, "bold")).pack(anchor="w", padx=18, pady=(16, 4))
		model: str = self.chatModel.get()
		disclosure: str = "Review this local action. Approval applies once." if model == LOCAL_MODEL else lang.tr("Allow once and share the result with {0}? Results can include file contents and command output.").format(model)
		if name == "plugin_permission":
			disclosure = "Review the plugin action. Shared permissions persist across updates and rollbacks."
		listening: voice.VoiceTurn | None = None
		if review:
			disclosure += " Expires in 24 seconds. Press Alt+A to allow or Esc to cancel."
			if self.talkDraft is not None:
				voice.hush()
				if self.talkTurn:
					self.talkTurn.stop.set()
					self.talkTurn = None
				disclosure += " Say cancel." if review["manual"] else " Say allow or cancel."
		ttk.Label(window, text=disclosure, wraplength=640, justify="left", foreground=MUTED).pack(anchor="w", padx=18, pady=(0, 10))
		if review.get("image"):
			from PIL import ImageTk
			preview = ImageTk.PhotoImage(review["image"], master=window)
			picture = tk.Label(window, image=preview, bd=0)
			picture.image = preview
			picture.pack()
		bar: ttk.Frame = ttk.Frame(window)
		bar.pack(side="bottom", fill="x", padx=18, pady=14)
		body: tk.Text = tk.Text(window, bg=WORKSPACE, fg=TEXT, font=(MONO_FONT, 10), wrap="char", padx=12, pady=10, bd=0, width=1, height=1)
		scroll: ttk.Scrollbar = ttk.Scrollbar(window, command=body.yview)
		scroll.pack(side="right", fill="y", padx=(0, 16))
		body.configure(yscrollcommand=scroll.set)
		body.pack(fill="both", expand=True, padx=(18, 0))
		body.tag_configure("add", foreground="#98d9b3")
		body.tag_configure("remove", foreground="#ffa8a8")
		for line in detail.split("\n"):
			tag: str = "add" if line.startswith("+") else "remove" if line.startswith("-") else "plain"
			body.insert("end", line + "\n", tag)
		body.configure(state="disabled")

		def finish(allowed: bool | str) -> None:
			if self.reviewWindow is not window:
				return
			if listening:
				listening.stop.set()
			self.reviewWindow = None
			window.destroy()
			decision.put(allowed)

		ttk.Button(bar, text="Approve" if name == "plugin_permission" else "Allow once", style="Apply.TButton", command=lambda: finish(True)).pack(side="right")
		# Not for the shell, which can do anything, nor for the tools that are reviewed every time by design.
		if not review and name not in coding_tools.ALWAYS_REVIEWED and name not in ("run_command", "run_background"):
			ttk.Button(bar, text="Always in this chat", style="Action.TButton", command=lambda: finish("always")).pack(side="right", padx=(0, 10))
		deny: ttk.Button = ttk.Button(bar, text="Decline", style="Action.TButton", command=lambda: finish(False))
		deny.pack(side="right", padx=10)
		window.protocol("WM_DELETE_WINDOW", lambda: finish(False))
		window.bind("<Escape>", lambda event: finish(False))
		if review:
			def hear() -> None:
				nonlocal listening
				if self.reviewWindow is not window or self.talkDraft is None or self.stopEvent.is_set():
					if listening:
						listening.stop.set()
					return
				if listening is None:
					listening = voice.VoiceTurn()
					threading.Thread(target=listening.listen, daemon=True).start()
				elif listening.done.is_set():
					answer: str = listening.text.strip().rstrip(".!?").casefold()
					if answer in ("cancel", "stop", "decline", "no"):
						finish(False)
						return
					if answer == "allow" and not review["manual"] and not voice.speaking():
						finish(True)
						return
					if listening.error:
						return
					listening = None
				window.after(100, hear)

			window.bind("<Alt-a>", lambda event: finish(True))
			window.bind("<Destroy>", lambda event: listening.stop.set() if event.widget is window and listening else None, add="+")
			window.after(24000, lambda: finish(False))
			window.after(450, hear)
		window.grab_set()
		deny.focus_set()

	def chooseDownload(self, add: bool = False) -> dict[str, int] | None:
		window: tk.Toplevel = self.dialog("Add model" if add else "Download model")
		repository: tk.StringVar = tk.StringVar(value="" if add else self.repo.get().strip())
		model: tk.StringVar = tk.StringVar()
		vision: tk.StringVar = tk.StringVar(value=NO_MMPROJ)
		files: dict[str, int] = {}
		selected: dict[str, int] | None = None
		loaded: str = ""
		pending: queue.Queue = queue.Queue()
		ttk.Label(window, text="Hugging Face URL or owner/model", foreground=MUTED).pack(anchor="w", padx=22)
		row: ttk.Frame = ttk.Frame(window)
		row.pack(fill="x", padx=22, pady=(5, 12))
		source: ttk.Combobox = ttk.Combobox(row, textvariable=repository, values=list(self.catalog), style="Settings.TCombobox", width=50)
		source.pack(side="left", fill="x", expand=True)
		ttk.Label(window, text="Model file", foreground=MUTED).pack(anchor="w", padx=22)
		modelBox: ttk.Combobox = ttk.Combobox(window, textvariable=model, state="readonly", style="Settings.TCombobox", width=62)
		modelBox.pack(fill="x", padx=22, pady=(5, 12))
		ttk.Label(window, text="Vision projector (optional)", foreground=MUTED).pack(anchor="w", padx=22)
		projector: ttk.Combobox = ttk.Combobox(window, textvariable=vision, state="readonly", style="Settings.TCombobox")
		projector.pack(fill="x", padx=22, pady=(5, 12))
		info: ttk.Label = ttk.Label(window, text="Loading file list...", foreground=MUTED, wraplength=510, justify="left")
		info.pack(anchor="w", padx=22)
		bar: ttk.Frame = ttk.Frame(window)
		bar.pack(fill="x", padx=22, pady=18)

		def preview(*args: str) -> None:
			confirm.state(["disabled"])
			save.state(["disabled"])
			if not loaded or repository.get().strip() != loaded:
				info.configure(text="Choose List files to load this repository.")
				return
			if not model.get():
				info.configure(text="No GGUF models found. Try another repository.")
				return

			names: list[str] = splitParts(model.get())
			if vision.get() != NO_MMPROJ:
				names.append(vision.get())
			if not names or any(name not in files for name in names):
				info.configure(text="The repository is missing part of this model.")
				return

			folder: Path = Path(repoDir(self.modelsDir.get(), loaded))
			missing: list[str] = [name for name in names if not (folder / name).is_file()]
			size: str = "Size unknown" if any(not files[name] for name in missing) else f"{sum(files[name] for name in missing) / 1e9:.2f} GB"
			quant = re.search(r"(?i)(?:^|[-_.])(IQ[1-4][A-Z0-9_]*|Q[0-9][A-Z0-9_]*|A[0-9]+[EF][0-9]+|BF16|F16|F32)(?=[.-]|$)", model.get())
			kind: str = quant.group(1).upper() if quant else lang.tr("Quantization unknown")
			weights: str = "unknown" if any(not files[name] for name in names) else f"{sum(files[name] for name in names) / 1073741824:.2f} GiB"
			info.configure(text=lang.tr("{0} | {1}\nEstimated weight memory: {2} across RAM and VRAM. Context and runtime need extra memory.\n{3}").format(kind, (lang.tr("{0} to download").format(size) if missing else lang.tr("Already installed")), weights, folder))
			save.state(["!disabled"])
			confirm.configure(text="Download" if missing else "Use model")
			confirm.state(["!disabled"])

		def saveModel() -> None:
			try:
				key: str = next((name for name in self.catalog if name.casefold() == loaded.casefold()), loaded)
				self.updateCatalog({**self.catalog, key: {"model": model.get(), "vision": vision.get(), "files": files}})
			except (OSError, ValueError) as error:
				info.configure(text=str(error))
				return
			if add:
				window.destroy()
			else:
				source["values"] = list(self.catalog)
				info.configure(text="Model saved. Choose Download to fetch the files or Cancel to close.")

		def accept() -> None:
			nonlocal selected
			if confirm.instate(["disabled"]):
				return
			selected = files
			self.repo.set(loaded)
			self.showFiles(files)
			self.modelFile.set(model.get())
			self.mmprojFile.set(vision.get())
			self.loadVision.set(vision.get() != NO_MMPROJ)
			window.destroy()

		def receive() -> None:
			nonlocal loaded, files
			try:
				repo, preferred, result = pending.get_nowait()
			except queue.Empty:
				window.after(60, receive)
				return
			refresh.state(["!disabled"])
			if repository.get().strip() != repo:
				if repository.get().strip() in self.catalog:
					refreshFiles()
				return
			if isinstance(result, Exception):
				info.configure(text="Could not load files. Check the repository, connection and access permissions.")
				return

			loaded = repo
			files = safeFiles(result)
			models: list[str] = modelChoices(files)
			projectors: list[str] = [NO_MMPROJ] + [name for name in sorted(files) if isMmproj(name)]
			modelBox["values"] = models
			projector["values"] = projectors
			saved: dict = self.catalog.get(repo, {})
			current: bool = repo == self.repo.get().strip()
			default: str = self.modelFile.get() if current else saved.get("model", "")
			if preferred and preferred not in files:
				info.configure(text="That GGUF file was not found in this repository.")
				return
			if preferred and not isMmproj(preferred):
				default = next((name for name in models if preferred in splitParts(name)), preferred)
			model.set(default if default in models else next(iter(models), ""))
			projected: str = self.mmprojFile.get() if current and self.loadVision.get() else saved.get("vision", NO_MMPROJ)
			if preferred and isMmproj(preferred):
				projected = preferred
			vision.set(projected if projected in projectors else NO_MMPROJ)
			preview()

		def refreshFiles() -> None:
			nonlocal loaded
			if refresh.instate(["disabled"]):
				return
			loaded = ""
			model.set("")
			vision.set(NO_MMPROJ)
			modelBox["values"] = ()
			projector["values"] = (NO_MMPROJ,)
			try:
				repo, preferred = parseRepo(repository.get())
			except ValueError as error:
				info.configure(text=str(error))
				return
			repository.set(repo)

			def fetch() -> None:
				try:
					pending.put((repo, preferred, repoFiles(repo)))
				except Exception as error:
					pending.put((repo, preferred, error))

			info.configure(text="Loading file list...")
			refresh.state(["disabled"])
			threading.Thread(target=fetch, daemon=True).start()
			window.after(60, receive)

		refresh: ttk.Button = ttk.Button(row, text="List files", style="Action.TButton", command=refreshFiles)
		refresh.pack(side="right", padx=(8, 0))
		confirm: ttk.Button = ttk.Button(bar, text="Download", style="Apply.TButton", command=accept)
		if not add:
			confirm.pack(side="right")
		save: ttk.Button = ttk.Button(bar, text="Add model", style="Apply.TButton" if add else "Action.TButton", command=saveModel)
		save.pack(side="right", padx=6)
		cancel: ttk.Button = ttk.Button(bar, text="Cancel", style="Action.TButton", command=window.destroy)
		cancel.pack(side="right", padx=8)
		for variable in (repository, model, vision):
			variable.trace_add("write", preview)
		source.bind("<Return>", lambda event: refreshFiles())
		source.bind("<<ComboboxSelected>>", lambda event: refreshFiles())
		if add:
			preview()
		else:
			refreshFiles()
		self.showDialog(window, source if add else cancel)
		return selected
