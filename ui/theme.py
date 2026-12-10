"""Dark palette, widget styles and transcript formatting."""
import re
import tkinter as tk
import webbrowser
from collections.abc import Callable
from tkinter import font as tkfont
from urllib.parse import urlsplit
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from ui import lang
from core.config import IS_WINDOWS, UI_FONT
from ui.lang import Raw

SHELL: str = "#121215"
WORKSPACE: str = "#09090b"
PANEL: str = "#1a1a20"
EDGE: str = "#34343e"
TEXT: str = "#ebebef"
MUTED: str = "#a4a4b0"
MONO_FONT: str = "Consolas" if IS_WINDOWS else "DejaVu Sans Mono"

# Bold, code, strikethrough, a [named](link), a bare web address and *italics*, in the order they win where two could start at the same place.
INLINE_RE: re.Pattern = re.compile(r"(\*\*[^*\n]+\*\*|`[^`\n]+`|~~[^~\n]+~~|\[[^\]\n]+\]\(https?://[^)\s]+\)|https?://[^\s<>\"'`)\]]+|(?<![\w*])\*[^*\s](?:[^*\n]*[^*\s])?\*(?![\w*]))")
LIST_ITEM: re.Pattern = re.compile(r"(\s*)(?:([-*+])|(\d+[.)]))\s+(?:\[([ xX])\]\s+)?(.*)")

TABLE_RULE: re.Pattern = re.compile(r"\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*")
IMAGE_LINE: re.Pattern = re.compile(r"\s*!\[[^\]]*\]\(<?([^)>]+)>?\)\s*")

def insertTable(view: tk.Text, rows: list[list[str]], source: str) -> None:
	"""A Markdown table as a grid in the text: bold header, a thin line between rows, cells that wrap. Right-click copies it as the Markdown it came from."""
	frame: tk.Frame = tk.Frame(view, bg=EDGE)
	menu: tk.Menu = tk.Menu(frame, tearoff=0, bg=PANEL, fg=TEXT, activebackground=EDGE, activeforeground=TEXT, bd=0)

	def copy() -> None:
		view.clipboard_clear()
		view.clipboard_append(source)

	menu.add_command(label="Copy table", command=copy)
	width: int = max(len(row) for row in rows)
	for number, row in enumerate(rows):
		for column in range(width):
			# The markers of bold and code are dropped: a cell is one plain label.
			cell: tk.Label = tk.Label(frame, text=Raw(re.sub(r"\*\*|`", "", row[column] if column < len(row) else "")), bg=WORKSPACE, fg=TEXT if number == 0 else "#c6c6cf", font=(UI_FONT, 10, "bold" if number == 0 else "normal"), wraplength=320, justify="left", anchor="nw", padx=10, pady=6)
			cell.grid(row=number, column=column, sticky="nsew", pady=(0, 1))
			cell.bind("<Button-3>", lambda event: menu.tk_popup(event.x_root, event.y_root))
			cell.bind("<MouseWheel>", lambda event: view.event_generate("<MouseWheel>", delta=event.delta) or "break")
			if not IS_WINDOWS:
				cell.bind("<Button-4>", lambda event: view.yview_scroll(-3, "units") or "break")
				cell.bind("<Button-5>", lambda event: view.yview_scroll(3, "units") or "break")
	view.window_create("end", window=frame, padx=10, pady=6)
	view.insert("end", "\n")

# ponytail: one small colouring for every language, line by line, so a string or comment that spans lines loses its colour after the first. Swap in a real highlighter if that starts to matter.
KEYWORDS: frozenset[str] = frozenset("""def class return if elif else for while in not and or is import from as try except finally with lambda yield pass break continue raise None True False async await
function const let var new this null undefined true false typeof switch case default throw catch public private protected static final void int float double bool boolean string char long short unsigned struct enum interface extends implements
package namespace using fn mut impl pub use match where type func go defer select chan map range end then do local nil echo fi done esac export self super trait override virtual template include define""".split())
HASH_COMMENTS: frozenset[str] = frozenset(("python", "py", "sh", "bash", "shell", "zsh", "powershell", "ps1", "yaml", "yml", "toml", "ruby", "rb", "perl", "r", "ini", "dockerfile", "makefile", "cmake"))
DASH_COMMENTS: frozenset[str] = frozenset(("sql", "lua", "haskell"))
PLAIN_BLOCKS: frozenset[str] = frozenset(("", "text", "txt", "output", "console", "log", "plain", "markdown", "md"))
COLORS: dict[str, str] = {"synComment": "#6f7787", "synString": "#a5d6a7", "synNumber": "#f0b47a", "synKeyword": "#8fb4ff"}

def insertCode(view: tk.Text, language: str, lines: list[str], baseTag: str) -> None:
	"""A code block: a small header with its language and a Copy link, then the code, coloured when the language is named."""
	taken: set[str] = {name for name in view.tag_names() if name.startswith("codeCopy") and view.tag_ranges(name)}
	link: str = next(f"codeCopy{number}" for number in range(len(taken) + 1) if f"codeCopy{number}" not in taken)
	source: str = "\n".join(lines)
	view.tag_configure("codeHead", foreground=MUTED, font=(UI_FONT, 8), spacing1=6)
	for name, color in COLORS.items():
		view.tag_configure(name, foreground=color)

	def copy(event: tk.Event) -> str:
		view.clipboard_clear()
		view.clipboard_append(source)
		# The transcript is read-only between redraws.
		state: str = str(view.cget("state"))
		view.configure(state="normal")
		first, last = view.tag_ranges(link)[:2]
		done: str = lang.tr("Copied")
		view.insert(first, done, view.tag_names(first))
		view.delete(f"{first}+{len(done)}c", f"{last}+{len(done)}c")
		view.configure(state=state)
		return "break"

	view.tag_bind(link, "<Button-1>", copy)
	view.tag_bind(link, "<Enter>", lambda event: view.configure(cursor="hand2"))
	view.tag_bind(link, "<Leave>", lambda event: view.configure(cursor="xterm"))
	view.insert("end", "{}   ".format((language or lang.tr("code"))), (baseTag, "code", "codeHead"))
	view.insert("end", lang.tr("Copy"), (baseTag, "code", "codeHead", link))
	view.insert("end", "\n", (baseTag, "code", "codeHead"))
	comment: str = r"#.*" if language in HASH_COMMENTS else r"--.*" if language in DASH_COMMENTS else r"//.*|/\*.*?\*/"
	token: re.Pattern = re.compile(r"(?P<synString>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|(?P<synComment>" + comment + r")|(?P<synNumber>\b\d[\w.]*)|(?P<word>[A-Za-z_]\w*)")
	for line in lines:
		if language in PLAIN_BLOCKS:
			view.insert("end", line + "\n", (baseTag, "code"))
			continue
		if language in ("diff", "patch"):
			view.insert("end", line + "\n", (baseTag, "code", "synString" if line.startswith("+") else "synNumber" if line.startswith("-") else "synComment" if line.startswith("@") else "code"))
			continue
		position: int = 0
		for found in token.finditer(line):
			kind: str = found.lastgroup
			if kind == "word" and found[0] not in KEYWORDS:
				continue
			view.insert("end", line[position:found.start()], (baseTag, "code"))
			view.insert("end", found[0], (baseTag, "code", "synKeyword" if kind == "word" else kind))
			position = found.end()
		view.insert("end", line[position:] + "\n", (baseTag, "code"))

def insertInline(view: tk.Text, line: str, tags: tuple) -> None:
	"""One line of text with its bold, italics, code, strikethrough and links."""
	for piece in INLINE_RE.split(line):
		if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
			view.insert("end", piece[2:-2], (*tags, "bold"))
		elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
			view.insert("end", piece[1:-1], (*tags, "inlinecode"))
		elif piece.startswith("~~") and piece.endswith("~~") and len(piece) > 4:
			view.insert("end", piece[2:-2], (*tags, "struck"))
		elif piece.startswith(("http://", "https://", "[")) and INLINE_RE.fullmatch(piece):
			label, _, address = piece[1:-1].partition("](") if piece.startswith("[") else ("", "", piece.rstrip(".,;:!?"))
			taken: set[str] = {name for name in view.tag_names() if name.startswith("webLink") and view.tag_ranges(name)}
			link: str = next(f"webLink{number}" for number in range(len(taken) + 1) if f"webLink{number}" not in taken)
			view.tag_bind(link, "<Button-1>", lambda event, address=address: webbrowser.open(address) and "break")
			view.tag_bind(link, "<Enter>", lambda event: view.configure(cursor="hand2"))
			view.tag_bind(link, "<Leave>", lambda event: view.configure(cursor="xterm"))
			view.insert("end", label or address, (*tags, "webLink", link))
			# A named link shows where it leads, so the name cannot hide the site.
			if label and label != address:
				view.insert("end", f" ({urlsplit(address).hostname or address})", (*tags, "linkSite"))
			view.insert("end", piece[len(address):] if not piece.startswith("[") else "", tags)
		elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2 and INLINE_RE.fullmatch(piece):
			view.insert("end", piece[1:-1], (*tags, "italic"))
		else:
			view.insert("end", piece, tags)

def insertMarkdown(view: tk.Text, text: str, baseTag: str, image: Callable[[str], bool] | None = None) -> None:
	"""Light markdown: ``` code blocks, # headings, - bullets, **bold**, `code`, | tables | and, where the caller can show them, ![images](path) on a line of their own."""
	if "list0" not in view.tag_names():
		# The base font of this text, slanted or struck; made once per text widget.
		base: tkfont.Font = tkfont.Font(font=view.cget("font"))
		view.tag_configure("italic", font=(base.actual("family"), base.actual("size"), "italic"))
		view.tag_configure("struck", overstrike=True, foreground=MUTED)
		view.tag_configure("webLink", foreground="#8fb4ff", underline=True)
		view.tag_configure("linkSite", foreground=MUTED)
		view.tag_configure("quote", foreground=MUTED, lmargin1=26, lmargin2=40)
		view.tag_configure("rule", foreground=EDGE)
		for level in range(4):
			view.tag_configure(f"list{level}", lmargin1=18 + level * 22, lmargin2=40 + level * 22, tabs=(40 + level * 22,))
	lines: list[str] = text.split("\n")
	index: int = 0
	while index < len(lines):
		line: str = lines[index]
		index += 1
		if line.strip().startswith("```"):
			# Up to the closing fence, or the end of a reply that was cut off inside the block.
			last: int = next((number for number in range(index, len(lines)) if lines[number].strip().startswith("```")), len(lines))
			insertCode(view, line.strip()[3:].strip().lower(), lines[index:last], baseTag)
			index = last + 1
			continue
		if line.lstrip().startswith("|") and index < len(lines) and "-" in lines[index] and TABLE_RULE.fullmatch(lines[index]):
			# The header, then every row after the rule line.
			last: int = index + 1
			while last < len(lines) and lines[last].lstrip().startswith("|"):
				last += 1
			insertTable(view, [[cell.strip() for cell in row.strip().strip("|").split("|")] for row in [line] + lines[index + 1:last]], "\n".join([line] + lines[index:last]))
			index = last
			continue
		shown: re.Match | None = IMAGE_LINE.fullmatch(line) if image else None
		if shown and image(shown[1].strip()):
			continue
		if re.match(r"#{1,6}\s", line):
			view.insert("end", line.lstrip("#").strip() + "\n", (baseTag, "heading"))
			continue
		if re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
			view.insert("end", "\u2500" * 48 + "\n", (baseTag, "rule"))
			continue
		if line.lstrip().startswith(">"):
			insertInline(view, "\u258e " + line.lstrip()[1:].strip(), (baseTag, "quote"))
			view.insert("end", "\n", (baseTag, "quote"))
			continue
		item: re.Match | None = LIST_ITEM.fullmatch(line)
		if item:
			# Two spaces, or one tab, of indent per level; the text of an item wraps under its own start, not under the mark.
			level: int = min(3, len(item[1].replace("\t", "  ")) // 2)
			mark: str = ("\u2611" if item[4].strip() else "\u2610") if item[4] else "\u2022" if item[2] else item[3]
			view.insert("end", mark + "\t", (baseTag, f"list{level}"))
			insertInline(view, item[5], (baseTag, f"list{level}"))
			view.insert("end", "\n", (baseTag, f"list{level}"))
			continue
		insertInline(view, line, (baseTag,))
		view.insert("end", "\n", (baseTag,))

def roundedPanel(canvas: tk.Canvas, left: int, top: int, right: int, bottom: int, radius: int, fill: str, border: str) -> int:
	return canvas.create_polygon(left, top + radius, left, top, left + radius, top, right - radius, top, right, top, right, top + radius, right, bottom - radius, right, bottom, right - radius, bottom, left + radius, bottom, left, bottom, left, bottom - radius, smooth=True, fill=fill, outline=border, tags="outline")

class Theme:
	def applyTheme(self, root: tk.Tk) -> ttk.Style:
		style: ttk.Style = ttk.Style(root)
		style.theme_use("clam")
		style.configure(".", background=SHELL, foreground=TEXT, fieldbackground=PANEL, bordercolor=EDGE, lightcolor=SHELL, darkcolor=SHELL, insertcolor=TEXT, selectbackground="#364963", selectforeground=TEXT, font=(UI_FONT, 10))
		style.configure("TNotebook", borderwidth=0)
		style.layout("TNotebook.Tab", [])
		style.configure("Nav.TButton", anchor="w", padding=(10, 7), background=SHELL, font=(UI_FONT, 10, "bold"))
		style.configure("Model.TButton", background=PANEL, foreground="#c6c6cf", arrowcolor=MUTED, borderwidth=0, padding=3, font=(UI_FONT, 9))
		style.map("Model.TButton", background=[("active", EDGE)])
		style.configure("Tool.TButton", background=PANEL, foreground="#c6c6cf", padding=(6, 3), font=(UI_FONT, 9))
		style.configure("Tool.TCheckbutton", background=PANEL, foreground=MUTED, padding=4, font=(UI_FONT, 9))
		style.layout("Tool.TCheckbutton", [("Checkbutton.label", {"sticky": "nswe"})])
		style.map("Tool.TCheckbutton", foreground=[("selected", "#9dbfff"), ("active", TEXT)])
		style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
		style.configure("Treeview", background=SHELL, fieldbackground=SHELL, foreground="#c3c3ce", rowheight=34, font=(UI_FONT, 10))
		style.map("Treeview", background=[("selected", "#292930")], foreground=[("selected", TEXT)])
		style.map("Treeview.Heading", background=[("pressed", EDGE), ("active", "#26262d")], foreground=[("active", TEXT)])
		style.configure("TPanedwindow", background=SHELL)
		style.configure("Sash", sashthickness=3, gripcount=0)
		style.configure("TButton", background="#232329", padding=(8, 5), borderwidth=0, anchor="center", width=0)
		style.map("TButton", background=[("pressed", "#41414c"), ("active", EDGE)])
		style.configure("Send.TButton", background=TEXT, foreground=WORKSPACE, font=(UI_FONT, 10, "bold"))
		style.map("Send.TButton", background=[("active", "#bbcfff")])
		style.configure("TCheckbutton", indicatorbackground=PANEL)
		style.map("TCheckbutton", background=[("active", EDGE)], indicatorbackground=[("selected", "#92b9ff")])
		style.configure("TEntry", padding=4)
		style.configure("TCombobox", padding=4, arrowcolor=MUTED, background=PANEL)
		style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)], background=[("active", EDGE)])
		for orientation in ("Vertical", "Horizontal"):
			scrollStyle: str = orientation + ".TScrollbar"
			style.configure(scrollStyle, troughcolor=SHELL, background=EDGE, arrowcolor=MUTED, arrowsize=10, gripcount=0, bordercolor=SHELL, lightcolor=SHELL, darkcolor=SHELL)
			style.map(scrollStyle, background=[("disabled", SHELL), ("active", "#555560")], arrowcolor=[("disabled", SHELL)])
		style.configure("Horizontal.TProgressbar", troughcolor="#202026", background="#84afff", thickness=2, borderwidth=0)
		style.configure("TLabelframe", bordercolor=EDGE)
		root.option_add("*TCombobox*Listbox.background", PANEL)
		root.option_add("*TCombobox*Listbox.foreground", TEXT)
		return style

	def styleControls(self, style: ttk.Style) -> None:
		# Stretch the center of each image to keep the corners round at any width.
		self.controlImages: dict[str, tk.PhotoImage] = {}
		for name, color in (("field", PANEL), ("hover", EDGE), ("button", "#26262d"), ("primary", TEXT), ("accent", "#b7d4ff"), ("active", "#23232c"), ("base", SHELL)):
			image: tk.PhotoImage = tk.PhotoImage(width=128, height=40)
			for y in range(40):
				inset: int = round(8 - (64 - max(0, 8 - y, y - 31) ** 2) ** 0.5)
				image.put(color, to=(inset, y, 128 - inset, y + 1))

			self.controlImages[name] = image

		images: dict[str, tk.PhotoImage] = self.controlImages
		for name, normal, hover in (("Action", "button", "hover"), ("Apply", "primary", "accent"), ("Section", "base", "active")):
			element: str = name + ".surface"
			style.element_create(element, "image", images[normal], ("pressed", images["accent"]), ("active", images[hover]), ("focus", images[hover]), border=8, padding=0, width=16, height=16, sticky="nsew")
			buttonStyle: str = name + ".TButton"
			style.layout(buttonStyle, [(element, {"sticky": "nsew", "children": [("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
			style.configure(buttonStyle, background=SHELL if name == "Section" else WORKSPACE, foreground=WORKSPACE if name == "Apply" else TEXT, padding=(12, 8), anchor="w" if name == "Section" else "center", font=(UI_FONT, 10, "bold" if name == "Apply" else "normal"))
			style.map(buttonStyle, background=[("active", SHELL if name == "Section" else WORKSPACE)], foreground=[("pressed", WORKSPACE)])

		style.element_create("Settings.field", "image", images["field"], ("focus", images["active"]), ("active", images["active"]), border=8, padding=0, width=16, height=16, sticky="nsew")
		arrow: tk.PhotoImage = tk.PhotoImage(width=25, height=10)
		for offset in range(5):
			arrow.put(MUTED, to=(5 + offset, 3 + offset, 7 + offset, 4 + offset))
			arrow.put(MUTED, to=(13 - offset, 3 + offset, 15 - offset, 4 + offset))

		images["arrow"] = arrow
		style.element_create("Settings.downarrow", "image", arrow)
		for kind in ("Entry", "Combobox"):
			children: list = [(kind + ".padding", {"sticky": "nsew", "children": [(kind + ".textarea", {"sticky": "nsew"})]})]
			if kind == "Combobox":
				children.insert(0, ("Settings.downarrow", {"side": "right", "sticky": ""}))

			control: str = "Settings.T" + kind
			style.layout(control, [("Settings.field", {"sticky": "nsew", "children": children})])
			style.configure(control, padding=(10, 8), arrowsize=14, arrowcolor=MUTED, background=WORKSPACE, insertcolor=TEXT)

		for key, outline in (("search", PANEL), ("searchFocus", EDGE)):
			surface: Image.Image = Image.new("RGB", (128, 128), SHELL)
			ImageDraw.Draw(surface).rounded_rectangle((0, 0, 127, 127), radius=32, fill=PANEL, outline=outline, width=4)
			images[key] = ImageTk.PhotoImage(surface.resize((32, 32), Image.Resampling.LANCZOS))

		style.element_create("Sidebar.field", "image", images["search"], ("focus", images["searchFocus"]), border=9, padding=0, width=16, height=16, sticky="nsew")
		style.layout("Sidebar.TEntry", [("Sidebar.field", {"sticky": "nsew", "children": [("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
		style.configure("Sidebar.TEntry", padding=(10, 8), background=SHELL, fieldbackground=PANEL, insertcolor=TEXT)
		style.configure("Selected.Action.TButton", anchor="w", background=SHELL)
