"""Manage local plugins from the Daedalus sidebar."""

import queue
import threading
import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from ui import lang
from . import _desktop, _plugins as plugins

if TYPE_CHECKING:
	from daedalus import Launcher

def show(app: "Launcher") -> None:
	if app.chatBusy:
		return

	manager: plugins.Manager = app.plugins
	window: tk.Toplevel = app.dialog("Plugins")
	body: ttk.Frame = ttk.Frame(window, padding=(22, 0, 22, 18))
	body.pack(fill="both", expand=True)
	body.columnconfigure(0, weight=1)
	body.rowconfigure(3, weight=1)
	body.rowconfigure(4, weight=1)
	ttk.Label(body, text="Repository URL").grid(row=0, column=0, sticky="w", pady=(0, 6))
	source: ttk.Entry = ttk.Entry(body, style="Settings.TEntry", width=60)
	source.grid(row=1, column=0, sticky="ew")
	ttk.Label(body, text="In chat, use /plugin install URL or run an installed command such as /bofad-review.", foreground="#a4a4b0").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 14))
	table: ttk.Frame = ttk.Frame(body)
	table.grid(row=3, column=0, columnspan=2, sticky="nsew")
	listing: ttk.Treeview = ttk.Treeview(table, columns=("name", "version", "state"), show="headings", height=4, selectmode="browse")
	for key, title, width in (("name", "Installed plugins", 310), ("version", "Version", 160), ("state", "Status", 120)):
		# Table headings and cells do not pass the translation hook.
		listing.heading(key, text=lang.tr(title), anchor="w")
		listing.column(key, width=width)

	scroll: ttk.Scrollbar = ttk.Scrollbar(table, command=listing.yview)
	scroll.pack(side="right", fill="y")
	listing.configure(yscrollcommand=scroll.set)
	listing.pack(fill="both", expand=True)
	info: ttk.Frame = ttk.Frame(body)
	info.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=10)
	details: tk.Text = tk.Text(info, height=6, width=60, wrap="word", background="#1a1a20", foreground="#ebebef", relief="flat", padx=10, pady=8, font=ttk.Style(window).lookup(".", "font") or "TkDefaultFont")
	detailScroll: ttk.Scrollbar = ttk.Scrollbar(info, command=details.yview)
	detailScroll.pack(side="right", fill="y")
	details.configure(yscrollcommand=detailScroll.set)
	details.pack(fill="both", expand=True)
	access: ttk.Frame = ttk.Frame(body)
	access.grid(row=5, column=0, columnspan=2, sticky="ew")
	ttk.Label(access, text="Permission").pack(side="left", padx=(0, 10))
	permission: ttk.Combobox = ttk.Combobox(access, state="readonly", exportselection=False)
	permission.pack(side="left", fill="x", expand=True)
	bar: ttk.Frame = ttk.Frame(body)
	bar.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(14, 0))
	status: ttk.Label = ttk.Label(body, foreground="#a4a4b0", wraplength=600)
	status.grid(row=7, column=0, columnspan=2, sticky="w", pady=(10, 0))
	items: list[dict] = []
	busy: bool = False

	def selected() -> dict:
		rows: tuple[str, ...] = listing.selection()
		return items[int(rows[0])] if rows else {}

	def controls(event: tk.Event | None = None) -> None:
		item: dict = selected()
		permission.selection_clear()
		granted: bool = permission.get() in item.get("permissions", [])
		grant.configure(text="Revoke" if granted else "Grant", state="normal" if permission.get() and not busy else "disabled")
		toggle.configure(text="Disable" if item.get("enabled") else "Enable")
		for button in (toggle, update, uninstall):
			button.configure(state="normal" if item and not busy else "disabled")

		rollback.configure(state="normal" if item.get("previous") and not busy else "disabled")
		review.configure(state="disabled" if busy else "normal")

	def display(event: tk.Event | None = None) -> None:
		item: dict = selected()
		description: str = lang.tr("Enter a repository URL to review a plugin before installing it.")
		if item:
			description = lang.tr("{0}\n{1}\nRevision  {2}\nComponents  {3}\nGranted  {4}").format(item['description'], item['url'], item['sha'], ', '.join(item['components']) or lang.tr("None"), ', '.join(item['permissions']) or lang.tr("None"))

		details.configure(state="normal")
		details.delete("1.0", "end")
		details.insert("1.0", description)
		details.configure(state="disabled")
		options: list[str] = item.get("available", [])
		permission.configure(values=options)
		if permission.get() not in options:
			permission.set(options[0] if options else "")

		controls()

	def refresh(name: str = "") -> None:
		nonlocal items
		items = manager.list()
		for plugin in items:
			try:
				manager.hookOptions(plugin)
			except (OSError, ValueError, KeyError, TypeError):
				status.configure(text=lang.tr("Could not read hook options for {0}").format(plugin["name"]))
		listing.delete(*listing.get_children())
		index: int = 0
		for row, item in enumerate(items):
			listing.insert("", "end", iid=str(row), values=(item["name"], item["version"], lang.tr("Enabled" if item["enabled"] else "Disabled")))
			if item["name"] == name:
				index = row

		if items:
			listing.selection_set(str(index))
			listing.see(str(index))

		display()

	def approve(action: str, message: str) -> bool:
		result: str | None = app.prompt(lang.tr(action + " plugin"), message, action)
		if not window.winfo_exists():
			return False

		window.grab_set()
		return bool(result) and not app.chatBusy

	def change(action: str) -> None:
		item: dict = selected()
		if not item or busy or app.chatBusy:
			return

		name: str = item["name"]
		key: str = permission.get()
		message: str = lang.tr("{0} {1}?").format(lang.tr(action), name) + f"\n{item['sha']}"
		if action == "Roll back":
			message += lang.tr("\nRestore the previous revision and its hooks and tools. Shared permissions keep your current choices.")
		elif action == "Grant":
			message += f"\n\n{key}\n"
			if key.startswith("always:"):
				message += lang.tr("This skill can add instructions to every chat sent to the selected provider.")
			else:
				message += lang.tr("This allows plugin code to run with your account's access to files and the network.")
		elif action == "Enable":
			message += lang.tr("\nPlugin instructions can be sent to the selected provider. Granted tools and hooks can run code.")
		elif action == "Revoke":
			message += "\n" + key

		skipReview: bool = app.autonomous and _desktop.fullAccess(app.desktop, app.current["id"])
		if not skipReview and not approve(action, message):
			return

		try:
			if action == "Uninstall":
				manager.remove(name)
			elif action == "Roll back":
				manager.rollback(name)
			elif action in ("Enable", "Disable"):
				manager.configure(name, "enabled", action == "Enable")
			else:
				manager.configure(name, key, action == "Grant")

			refresh(name)
			status.configure(text="Plugins updated.")
		except Exception as error:
			status.configure(text=str(error))

	def download(check: bool = False) -> None:
		nonlocal busy
		if busy or app.chatBusy:
			return

		item: dict = selected() if check else {}
		url: str = item["url"] if item else source.get().strip()
		if not url:
			status.configure(text="Enter a repository URL.")
			return

		busy = True
		controls()
		status.configure(text="Checking for updates..." if check else "Reading plugin...")
		results: queue.SimpleQueue = queue.SimpleQueue()

		def fetch() -> None:
			try:
				if item and manager.check(item["name"]) == item["sha"]:
					results.put(None)
					return

				results.put(manager.prepare(url))
			except Exception as error:
				results.put(error)

		def poll() -> None:
			nonlocal busy
			if not window.winfo_exists():
				return

			try:
				result: dict | Exception | None = results.get_nowait()
			except queue.Empty:
				app.root.after(60, poll)
				return

			busy = False
			controls()
			if isinstance(result, Exception):
				status.configure(text=str(result))
				return

			if result is None:
				status.configure(text=lang.tr("{0} is up to date.").format(item['name']))
				return

			if item and item["name"] != result["name"]:
				status.configure(text="The repository now identifies a different plugin.")
				return

			action: str = "Install"
			for installed in items:
				if installed["name"] == result["name"]:
					action = "Update"
					break

			message: str = lang.tr("{0}  {1}\n{2}\nRevision  {3}\n\nInstructions can be sent to the selected provider. Hooks and tools are enabled by default and can run code with your account access.\n\n{4}").format(result['name'], result['version'], result['url'], result['sha'], ', '.join(result['components'])[:240])
			status.configure(text="")
			if not approve(action, message):
				return

			try:
				manager.install(result)
				refresh(result["name"])
				status.configure(text=lang.tr("Installed {0} at {1}.").format(result['name'], result['sha'][:12]))
			except Exception as error:
				status.configure(text=str(error))

		threading.Thread(target=fetch, daemon=True).start()
		app.root.after(60, poll)

	review: ttk.Button = ttk.Button(body, text="Review plugin", style="Apply.TButton", command=download)
	review.grid(row=1, column=1, padx=(8, 0))
	grant: ttk.Button = ttk.Button(access, command=lambda: change(grant["text"]))
	grant.pack(side="left", padx=(8, 0))
	toggle: ttk.Button = ttk.Button(bar, command=lambda: change(toggle["text"]))
	update: ttk.Button = ttk.Button(bar, text="Check for updates", command=lambda: download(True))
	rollback: ttk.Button = ttk.Button(bar, text="Roll back", command=lambda: change("Roll back"))
	uninstall: ttk.Button = ttk.Button(bar, text="Uninstall", command=lambda: change("Uninstall"))
	for button in (toggle, update, rollback, uninstall):
		button.pack(side="left", padx=(0, 8))

	ttk.Button(bar, text="Close", style="Action.TButton", command=window.destroy).pack(side="right")
	listing.bind("<<TreeviewSelect>>", display)
	permission.bind("<<ComboboxSelected>>", controls)
	permission.bind("<FocusIn>", lambda event: permission.after_idle(permission.selection_clear))
	source.bind("<Return>", lambda event: download())
	try:
		refresh()
	except Exception as error:
		display()
		status.configure(text=str(error))

	app.showDialog(window, source)

