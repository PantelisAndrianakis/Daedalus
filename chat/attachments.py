"""Read attachments and display local image previews."""
import base64
import hashlib
import io
import mimetypes
import os
import subprocess
import threading
import tkinter as tk
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from tkinter import ttk

from PIL import Image, ImageOps, ImageTk

from core.config import HERE, IMAGE_PATTERNS, UI_FONT
from ui.theme import EDGE, SHELL, TEXT, WORKSPACE
from ui import lang

def imageDataUrl(path: str) -> str:
	with open(path, "rb") as f:
		return f"data:{mimetypes.guess_type(path)[0] or 'image/png'};base64,{base64.b64encode(f.read()).decode('ascii')}"

def attachmentPreview(url: str, fullSize: bool = False, bounds: tuple[int, int] = (92, 60)) -> ImageTk.PhotoImage | None:
	try:
		data: bytes = base64.b64decode(url.split(",", 1)[1], validate=True)
		with Image.open(io.BytesIO(data)) as source:
			if fullSize:
				return ImageTk.PhotoImage(ImageOps.exif_transpose(source))
			source.thumbnail(bounds, Image.Resampling.LANCZOS)
			preview: Image.Image = ImageOps.exif_transpose(source)
			preview.thumbnail(bounds, Image.Resampling.LANCZOS)
			return ImageTk.PhotoImage(preview)
	except (IndexError, ValueError, OSError, Image.DecompressionBombError):
		return None

class AttachmentControls:
	def dropFiles(self, event: tk.Event) -> str:
		if self.pendingSend or self.readingDrop:
			self.showChatStatus("Wait for the pending message or attachment to finish.")
			return "refuse_drop"
		paths: list[Path] = [Path(name) for name in self.root.tk.splitlist(event.data)]
		if not paths:
			return "refuse_drop"
		chat: dict = self.current
		results: list = []
		errors: list[str] = []
		vision: bool = bool(self.settings["load_vision"] and self.settings["mmproj_file"])

		def readFiles() -> None:
			for path in paths:
				try:
					if not path.is_file():
						raise ValueError("Drop a file, not a folder.")
					suffix: str = path.suffix.lower()
					if suffix in IMAGE_PATTERNS.replace("*", "").split():
						if not vision:
							raise ValueError("Vision is off.")
						with Image.open(path) as image:
							image.verify()
						results.append(imageDataUrl(str(path)))
						continue

					if path.stat().st_size > 20_000_000:
						raise ValueError("Use a file path for large documents.")
					if suffix == ".pdf":
						from pypdf import PdfReader
						with path.open("rb") as source:
							reader = PdfReader(source)
							text = "\n".join(page.extract_text() or "" for page in reader.pages)
					elif suffix == ".docx":
						with zipfile.ZipFile(path) as archive:
							info = archive.getinfo("word/document.xml")
							if info.file_size > 20_000_000:
								raise ValueError("Use a file path for large documents.")
							body = ElementTree.fromstring(archive.read(info))
						paragraphs: list[str] = []
						for paragraph in body.findall(".//{*}p"):
							paragraphs.append("".join(node.text or "" for node in paragraph.findall(".//{*}t")))
						text = "\n".join(paragraphs)
					else:
						text = path.read_text(encoding="utf-8-sig")
					if not text.strip() or "\x00" in text:
						raise ValueError("No readable text found.")
					results.append({"name": path.name, "text": text})
				except UnicodeDecodeError:
					errors.append(lang.tr("{0}: unsupported file type or encoding.").format(path.name))
				except Exception as error:
					errors.append(f"{path.name}: {error}")

		def finishDrop() -> None:
			if worker.is_alive():
				self.root.after(40, finishDrop)
				return
			self.readingDrop = False
			if self.current is not chat:
				self.showChatStatus("Chat changed. Drop the files again.")
				return
			self.addAttachments(results)
			self.showChatStatus(errors[0] if errors else "Files attached. Review before sending.", transient=True)
			self.input.focus_set()

		self.readingDrop = True
		self.showChatStatus("Reading attachments...")
		worker = threading.Thread(target=readFiles, daemon=True)
		worker.start()
		self.root.after(40, finishDrop)
		return "copy"

	def imageMenu(self, event: tk.Event, url: str, file: str = "") -> str:
		action = self.popup(event.x_root, event.y_root, ["Copy", "Open folder"])
		if action is None:
			return "break"
		if action == 1 and file and os.path.isfile(file):
			subprocess.Popen(["explorer.exe", "/select,", file] if os.name == "nt" else ["xdg-open", os.path.dirname(file)])
			return "break"

		try:
			data: bytes = base64.b64decode(url.split(",", 1)[1], validate=True)
			with Image.open(io.BytesIO(data)) as source:
				if action == 1:
					folder: Path = Path(HERE, "temp", "images")
					folder.mkdir(parents=True, exist_ok=True)
					suffix: str = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp", "BMP": "bmp"}[source.format]
					file: Path = folder / f"{hashlib.sha256(data).hexdigest()[:20]}.{suffix}"
					if not file.exists():
						with file.open("xb") as output:
							output.write(data)
					elif file.read_bytes() != data:
						raise ValueError("The exported image has been modified.")
					if os.name == "nt":
						subprocess.Popen(["explorer.exe", "/select,", str(file)])
					else:
						subprocess.Popen(["xdg-open", str(folder)])
					return "break"

				image: Image.Image = ImageOps.exif_transpose(source)
				png: io.BytesIO = io.BytesIO()
				image.save(png, "PNG")
				if os.name == "nt":
					import win32clipboard as clipboard

					bitmap: io.BytesIO = io.BytesIO()
					image.convert("RGB").save(bitmap, "BMP")
					clipboard.OpenClipboard(self.root.winfo_id())
					try:
						clipboard.EmptyClipboard()
						clipboard.SetClipboardData(clipboard.RegisterClipboardFormat("PNG"), png.getvalue())
						clipboard.SetClipboardData(clipboard.CF_DIB, bitmap.getvalue()[14:])
					finally:
						clipboard.CloseClipboard()
				else:
					command: list[str] = ["wl-copy", "--type", "image/png"] if os.getenv("WAYLAND_DISPLAY") else ["xclip", "-selection", "clipboard", "-t", "image/png"]
					subprocess.run(command, input=png.getvalue(), check=True)
				self.showChatStatus("Image copied.", transient=True)
		except Exception as error:
			self.showChatStatus(lang.tr("Image action failed: {0}").format(error), transient=True)
		return "break"

	def openImage(self, url: str) -> None:
		photo: ImageTk.PhotoImage | None = attachmentPreview(url, fullSize=True)
		if photo is None:
			self.showChatStatus("Cannot open this image.", transient=True)
			return

		width: int = photo.width()
		height: int = photo.height()
		window: tk.Toplevel = self.dialog(lang.tr("Image   {0} x {1}   (100%)").format(width, height))
		canvas: tk.Canvas = tk.Canvas(window, bg=WORKSPACE, highlightthickness=0, width=min(width, self.root.winfo_width() - 64), height=min(height, self.root.winfo_height() - 120), scrollregion=(0, 0, width, height), cursor="fleur")
		canvas.photo = photo
		canvas.create_image(0, 0, anchor="nw", image=photo)
		horizontal: ttk.Scrollbar = ttk.Scrollbar(window, orient="horizontal", command=canvas.xview)
		vertical: ttk.Scrollbar = ttk.Scrollbar(window, command=canvas.yview)
		canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
		horizontal.pack(side="bottom", fill="x")
		vertical.pack(side="right", fill="y")
		canvas.pack(fill="both", expand=True)
		canvas.bind("<Button-3>", lambda event: self.imageMenu(event, url))
		canvas.bind("<ButtonPress-1>", lambda event: canvas.scan_mark(event.x, event.y))
		canvas.bind("<B1-Motion>", lambda event: canvas.scan_dragto(event.x, event.y, gain=1))
		canvas.bind("<MouseWheel>", lambda event: canvas.yview_scroll(-1 if event.delta > 0 else 1, "units"))
		window.update_idletasks()
		x: int = self.root.winfo_x() + (self.root.winfo_width() - window.winfo_reqwidth()) // 2
		y: int = self.root.winfo_y() + (self.root.winfo_height() - window.winfo_reqheight()) // 2
		window.geometry(f"+{x}+{y}")
		window.deiconify()
		canvas.focus_set()

	def attachImage(self) -> None:
		if self.visionReady():
			self.addImages([imageDataUrl(path) for path in self.choosePaths(True)])

	def pasteImage(self, _event: tk.Event) -> str | None:
		"""Ctrl+V: an image (or copied image files) on the clipboard is attached; anything else pastes as text."""
		try:
			from PIL import ImageGrab
			clip: object = ImageGrab.grabclipboard()
		except Exception:
			return None  # No Pillow, or no clipboard tool on Linux (xclip / wl-paste)
		urls: list[str] = []
		if isinstance(clip, Image.Image):
			buffer: io.BytesIO = io.BytesIO()
			clip.save(buffer, "PNG")
			urls.append("data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"))
		elif isinstance(clip, list):
			urls = [imageDataUrl(path) for path in clip if os.path.splitext(path)[1].lower() in IMAGE_PATTERNS.replace("*", "").split()]
		if not urls:
			return None
		if self.visionReady():
			self.addImages(urls)
		return "break"

	def visionReady(self) -> bool:
		if self.settings["load_vision"] and self.settings["mmproj_file"]:
			return True
		self.showChatStatus("Vision is off. Turn on \"Load vision for image attachments\" in Settings and restart the server to send images.")
		return False

	def addImages(self, urls: list[str]) -> None:
		self.addAttachments(urls)

	def addAttachments(self, items: list) -> None:
		for item in items:
			card = tk.Frame(self.previews, bg="#26262d", highlightbackground=EDGE, highlightthickness=1)
			card.document = isinstance(item, dict)
			photo = None if card.document else attachmentPreview(item)
			remove = tk.Button(card, text="\u00d7", font=(UI_FONT, 10, "bold"), bg=SHELL, fg=TEXT, activebackground=EDGE, activeforeground=TEXT, cursor="hand2", relief="flat", bd=0, highlightthickness=0, command=lambda item=card: self.removeAttachment(item))
			label = tk.Label(card, bg="#26262d", image=photo, text=item["name"] if card.document else "", wraplength=78, font=(UI_FONT, 9), fg=TEXT)
			label.image = photo
			if card.document:
				self.pendingDocuments.append(item)
			else:
				self.pendingImages.append(item)
				for widget in (card, label):
					widget.configure(cursor="hand2")
					widget.bind("<Button-3>", lambda event, image=item: self.imageMenu(event, image))
					widget.bind("<Button-1>", lambda event, image=item: self.openImage(image))
			label.place(relx=0.5, rely=0.5, anchor="center")
			remove.place(relx=1, x=-1, y=1, anchor="ne", width=18, height=18)
			remove.lift()
			self.previews.create_window(4 + len(self.previews.find_all()) * 106, 2, anchor="nw", window=card, width=98, height=64)
		if items:
			self.layoutAttachments()
			self.previews.xview_moveto(1)

	def removeAttachment(self, card: tk.Frame) -> None:
		siblings: list = self.previews.winfo_children()
		index: int = siblings.index(card)
		position: int = sum(1 for other in siblings[:index] if other.document == card.document)
		if card.document:
			self.pendingDocuments.pop(position)
		else:
			self.pendingImages.pop(position)
		self.previews.delete(self.previews.find_all()[index])
		card.destroy()
		for position, item in enumerate(self.previews.find_all()):
			self.previews.coords(item, 4 + position * 106, 2)
		self.layoutAttachments()
		self.input.focus_set()

	def layoutAttachments(self) -> None:
		self.suggestReply()
		width: int = 106 * (len(self.pendingImages) + len(self.pendingDocuments))
		self.previews.configure(scrollregion=(0, 0, width, 68))
		if not width:
			self.previews.pack_forget()
			self.previewScroll.pack_forget()
			self.fitComposer()
			return
		self.previews.pack(side="top", fill="x", before=self.input)
		if width > self.input.winfo_width():
			self.previewScroll.pack(side="top", fill="x", before=self.input)
		else:
			self.previewScroll.pack_forget()
		self.fitComposer()

	def fitComposer(self) -> None:
		"""Grow the composer one line per wrapped line past two, up to half the window height."""
		base: int = 134
		if self.previews.winfo_manager():
			base = 202 + (self.previewScroll.winfo_reqheight() if self.previewScroll.winfo_manager() else 0)
		if self.queueFrame.winfo_manager():
			base += self.queueFrame.winfo_reqheight()
		lines: int = int(self.input.tk.call(str(self.input), "count", "-update", "-displaylines", "1.0", "end"))
		lineHeight: int = int(self.input.tk.call("font", "metrics", self.input.cget("font"), "-linespace"))
		extra: int = max(0, min((lines - 2) * lineHeight, self.root.winfo_height() // 2 - base))
		if int(self.composer.cget("height")) != base + extra:
			self.composer.configure(height=base + extra)
			self.input.see("insert")
