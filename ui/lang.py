"""Interface translations. media/lang/<code>.txt holds one 'English text=translation' line per piece of interface text; the English text in the code is the key, so a missing line just stays English."""
import os
import re
import tkinter as tk
from tkinter import ttk

from core.config import HERE

LANG_DIR: str = os.path.join(HERE, "media", "lang")
# English text -> text of the chosen language; empty for English.
TABLE: dict[str, str] = {}
# The places of a message that the code fills in: {0}, {1:,}, also the doubled braces of a literal one.
PLACES: re.Pattern = re.compile(r"\{\{|\}\}|\{[^{}]*\}")

class Raw(str):
	"""Text a widget shows as it is: content such as a table cell of a reply, never interface text."""

class Choices(ttk.Combobox):
	"""A drop-down whose choices show in the chosen language while its variable keeps the English, which is what the code compares and saves. A choice without a translation, such as a model name, shows as it is."""

	def __init__(self, master: tk.Misc, textvariable: tk.Variable, values: list | tuple = (), **options) -> None:
		self.real: tk.Variable = textvariable
		self.english: list[str] = [str(value) for value in values]
		# What the box shows; the two variables follow each other.
		self.shown: tk.StringVar = tk.StringVar(master)
		super().__init__(master, textvariable=self.shown, **options)
		self.real.trace_add("write", lambda *change: self.retranslate())
		self.shown.trace_add("write", self.picked)
		self.retranslate()

	def picked(self, *change: str) -> None:
		text: str = self.shown.get()
		english: str = next((value for value in self.english if tr(value) == text), text)
		if str(self.real.get()) != english:
			self.real.set(english)

	def retranslate(self) -> None:
		try:
			super().configure(values=[tr(value) for value in self.english])
			text: str = tr(str(self.real.get()))
			if self.shown.get() != text:
				self.shown.set(text)
		except tk.TclError:
			# The box is gone and its variable lives on.
			pass

	def configure(self, cnf: dict | None = None, **options):
		merged: dict = {**(cnf or {}), **options}
		if "values" in merged:
			self.english = [str(value) for value in merged["values"]]
			merged["values"] = [tr(value) for value in self.english]
		return super().configure(**merged) if merged else super().configure()

	config = configure

def read(code: str) -> dict[str, str]:
	"""The lines of one language file as key -> text; '#' lines are comments and \\n stands for a line break."""
	table: dict[str, str] = {}
	with open(os.path.join(LANG_DIR, code + ".txt"), encoding="utf-8-sig") as file:
		for line in file:
			if line.strip() and not line.startswith("#") and "=" in line:
				key, text = line.rstrip("\n").split("=", 1)
				# A text whose {0} places differ from the English would crash or lose a value when it is filled in, so it stays English.
				if sorted(PLACES.findall(key)) == sorted(PLACES.findall(text)):
					table[key.replace("\\n", "\n")] = text.replace("\\n", "\n")
	return table

def names() -> dict[str, str]:
	"""Language name -> code for every readable file, English first."""
	found: dict[str, str] = {}
	try:
		for name in sorted(os.listdir(LANG_DIR), key=lambda name: (name != "en.txt", name)):
			if name.endswith(".txt"):
				found[read(name[:-4]).get("lang.name", name[:-4])] = name[:-4]
	except (OSError, UnicodeDecodeError):
		pass
	return found or {"English": "en"}

def tr(text: str) -> str:
	"""The text in the chosen language, with the spaces around it kept; unknown text and content marked Raw come back unchanged."""
	if type(text) is not str or not TABLE:
		return text
	core: str = text.strip()
	return text.replace(core, TABLE[core], 1) if core in TABLE else text

def stats(text: str) -> str:
	"""The line under a reply in the chosen language. It is stored in English, because the usage count and the chat view read it back; only what is shown is translated."""
	speed: re.Match | None = re.fullmatch(r"([\d.]+) tok/s, (\d+) tokens, ([\d.]+) s", text)
	if speed:
		return tr("{0} tok/s, {1} tokens, {2} s").format(*speed.groups())
	if text in ("stopped", "redirected"):
		return tr(text)
	if text.startswith("error: "):
		return tr("error: {0}").format(text[7:])
	timed: re.Match | None = re.fullmatch(r"(.*), ([\d.]+) s", text)
	if timed:
		return timed[1] + ", " + tr("{0} s").format(timed[2])
	return text

def load(code: str) -> None:
	"""Fill the table with one language; English, or a file that cannot be read, leaves it empty."""
	TABLE.clear()
	if code != "en":
		try:
			TABLE.update(read(code))
		except (OSError, UnicodeDecodeError):
			pass
	TABLE.pop("lang.name", None)

def install(code: str) -> None:
	"""Choose the language and hook the translation in. Called once, before any widget is built."""
	load(code)
	# ponytail: one hook where tkinter turns widget options into Tcl, so every text= and label= is translated without a tr() at each of several hundred call sites. Text put together from pieces, text inserted into the chat and combobox values do not pass here; those are wrapped in tr() where they are written.
	options = tk.Misc._options
	title = tk.Wm.wm_title

	def translatedOptions(self: tk.Misc, cnf: dict | tuple | None, kw: dict | None = None) -> tuple:
		merged: dict | None = tk._cnfmerge((cnf, kw)) if kw else tk._cnfmerge(cnf)
		if isinstance(merged, dict) and (type(merged.get("text")) is str or type(merged.get("label")) is str):
			merged = dict(merged)
			for key in ("text", "label"):
				if type(merged.get(key)) is str:
					if key == "text":
						# The English is kept on the widget, so switch() can show it in another language later.
						self.langText = merged[key]
					merged[key] = tr(merged[key])
		return options(self, merged)

	def translatedTitle(self: tk.Wm, string: str | None = None) -> str:
		return title(self, tr(string) if string is not None else None)

	tk.Misc._options = translatedOptions
	tk.Wm.wm_title = tk.Wm.title = translatedTitle

def switch(code: str, root: tk.Misc) -> None:
	"""Change the language while the app runs: every widget that shows a text is given its English again, which the hook turns into the new language. ponytail: menus already built, text drawn on a canvas and messages with values filled in keep the old language until they are next written; rebuild those too if it matters."""
	load(code)
	waiting: list[tk.Misc] = [root]
	while waiting:
		widget: tk.Misc = waiting.pop()
		waiting.extend(widget.winfo_children())
		if isinstance(widget, Choices):
			widget.retranslate()
		text: str | None = getattr(widget, "langText", None)
		if text is not None:
			try:
				widget.configure(text=text)
			except tk.TclError:
				# A canvas or menu: the text belonged to one of its items, not to the widget.
				pass

if __name__ == "__main__":
	# Self-check: every language file has exactly the keys of en.txt, and no translation is empty.
	english: dict[str, str] = read("en")
	assert all(key == text for key, text in english.items() if key != "lang.name"), "en.txt: a text differs from its key"
	for name, code in names().items():
		table: dict[str, str] = read(code)
		assert set(table) == set(english), (code, sorted(set(table) ^ set(english))[:5])
		assert all(text.strip() for text in table.values()), code
		assert all(key.count("\n") == text.count("\n") for key, text in table.items() if key.count("\n") < 3), code
	print("lang ok,", len(names()), "languages,", len(english) - 1, "texts")
