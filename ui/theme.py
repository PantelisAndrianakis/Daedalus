"""Dark palette, widget styles and transcript formatting."""
import re
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from core.config import IS_WINDOWS, UI_FONT

SHELL: str = "#121215"
WORKSPACE: str = "#09090b"
PANEL: str = "#1a1a20"
EDGE: str = "#34343e"
TEXT: str = "#ebebef"
MUTED: str = "#a4a4b0"
MONO_FONT: str = "Consolas" if IS_WINDOWS else "DejaVu Sans Mono"

INLINE_RE: re.Pattern = re.compile(r"(\*\*[^*\n]+\*\*|`[^`\n]+`)")

def insertMarkdown(view: tk.Text, text: str, baseTag: str) -> None:
	"""Light markdown: ``` code blocks, # headings, - bullets, **bold**, `code`."""
	inCode: bool = False
	for line in text.split("\n"):
		if line.strip().startswith("```"):
			inCode = not inCode
			continue
		if inCode:
			view.insert("end", line + "\n", (baseTag, "code"))
			continue
		if line.startswith("#"):
			view.insert("end", line.lstrip("#").strip() + "\n", (baseTag, "heading"))
			continue
		if line.lstrip().startswith(("- ", "* ")):
			line = line.replace("- ", "• ", 1).replace("* ", "• ", 1)
		for piece in INLINE_RE.split(line):
			if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
				view.insert("end", piece[2:-2], (baseTag, "bold"))
			elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
				view.insert("end", piece[1:-1], (baseTag, "inlinecode"))
			else:
				view.insert("end", piece, (baseTag,))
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
