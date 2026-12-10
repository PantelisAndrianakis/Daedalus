"""Local video preview for chat links and generated videos. Sound plays through ffplay when it is installed."""
import queue
import shutil
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk
from tools.media._video import FLAGS, command, duration
from ui import lang

# ponytail: ffplay plays the sound beside the Tk frames, so long videos can drift apart by a few frames; seeking or pausing lines them up again.
AUDIO: str = shutil.which("ffplay") or ""

class Player(tk.Toplevel):
	def __init__(self, parent: tk.Widget, path: Path):
		super().__init__(parent, bg="#111115")
		self.title(path.name if AUDIO else lang.tr("{0} | Silent preview").format(path.name))
		self._path = path
		self._label = tk.Label(self, bg="black", fg="white", text="Opening video...")
		self._label.pack(fill="both", expand=True)
		self._button = ttk.Button(self, text="Pause", command=self.toggle)
		self._button.pack(side="left", padx=8, pady=8)
		self._clock = ttk.Label(self, text=lang.tr("{0} s").format("0.0"))
		self._clock.pack(side="right", padx=8)
		self._slider = ttk.Scale(self, state="disabled")
		self._slider.pack(fill="x", expand=True, padx=8, pady=10)
		self._slider.bind("<ButtonPress-1>", self.drag)
		self._slider.bind("<ButtonRelease-1>", self.seek)
		self.geometry("800x500")
		self._playing = True
		self._dragging = False
		self._end = False
		self._process = None
		self._audio = None
		self._lock = threading.Lock()
		self.bind("<Destroy>", self.close)
		self.start(0)
		self.after(10, self.tick)

	def cancel(self) -> None:
		with self._lock:
			if hasattr(self, "_stop"):
				self._stop.set()
			if self._process is not None:
				self._process.kill()
				self._process = None
		self.mute()

	def close(self, event: tk.Event) -> None:
		if event.widget == self:
			self.cancel()

	def toggle(self) -> None:
		self._playing = not self._playing
		if self._end:
			self.start(0)
		elif self._playing:
			self.sound(self._position)
		else:
			self.mute()
		self._button.configure(text="Pause" if self._playing else "Play")

	def drag(self, event: tk.Event) -> None:
		self._dragging = True

	def seek(self, event: tk.Event) -> None:
		self._dragging = False
		if not self._slider.instate(["disabled"]):
			self.start(min(self._slider.get(), max(0, float(self._slider["to"]) - 0.1)))

	def start(self, second: float) -> None:
		self.cancel()
		self._stop = threading.Event()
		self._frames = queue.Queue(3)
		self._end = False
		self._first = True
		self._position = second
		threading.Thread(target=self.decode, args=(second, self._stop, self._frames), daemon=True).start()
		if self._playing:
			self.sound(second)

	def sound(self, second: float) -> None:
		self.mute()
		if AUDIO:
			self._audio = subprocess.Popen([AUDIO, "-nodisp", "-autoexit", "-vn", "-loglevel", "quiet", "-ss", str(second), str(self._path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FLAGS)

	def mute(self) -> None:
		if self._audio is not None:
			self._audio.kill()
			self._audio = None

	def decode(self, second: float, stop: threading.Event, frames: queue.Queue) -> None:
		def send(item: object) -> None:
			while not stop.is_set():
				try:
					frames.put(item, timeout=0.1)
					return
				except queue.Full:
					continue

		try:
			send(duration(self._path))
			options: list[str] = ["-ss", str(second), "-i", str(self._path), "-map", "0:V:0", "-vf", "fps=20,scale=800:450:force_original_aspect_ratio=decrease,pad=800:450:(ow-iw)/2:(oh-ih)/2", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
			with self._lock:
				if stop.is_set():
					return
				process: subprocess.Popen = subprocess.Popen(command(self._path) + options, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS)
				self._process = process

			with process:
				while not stop.is_set():
					data: bytes = process.stdout.read(800 * 450 * 3)
					if len(data) != 800 * 450 * 3:
						break
					send(data)
			send("Video decoding failed." if process.returncode else None)
		except (ValueError, OSError) as error:
			send(str(error))

	def tick(self) -> None:
		started: float = time.monotonic()
		if self._dragging or self._end or not (self._playing or self._first):
			self.after(max(1, 50 - round((time.monotonic() - started) * 1000)), self.tick)
			return
		try:
			item: object = self._frames.get_nowait()
		except queue.Empty:
			self.after(10, self.tick)
			return

		if isinstance(item, float):
			self._slider.configure(to=item, state="normal")
		elif isinstance(item, bytes):
			self._first = False
			self._image = ImageTk.PhotoImage(Image.frombytes("RGB", (800, 450), item), master=self)
			self._label.configure(image=self._image)
			self._slider.set(self._position)
			self._clock.configure(text=lang.tr("{0} / {1} s").format(f"{self._position:.1f}", f"{float(self._slider['to']):.1f}"))
			self._position += 0.05
		else:
			self._playing = False
			self._end = True
			self._button.configure(text="Replay")
			if item or self._first:
				self._label.configure(image="", text=item or "No frames at this position.")
		self.after(max(1, 50 - round((time.monotonic() - started) * 1000)), self.tick)
