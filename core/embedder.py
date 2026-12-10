"""A second, small llama.cpp server that turns text into vectors for memory search. It runs on the CPU, so the chat model keeps the GPU."""
import atexit
import json
import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import numpy

from chat import recall
from tools import _logs
from core.config import EventQueue, NO_WINDOW, mediaModels, sizeLabel
from core.downloads import download
from core.models import hfHeaders, repoDir, repoFiles
from core.server import findServer, freePort

# Qwen3 embedding models want the search text introduced like this; stored text goes in as it is.
QUERY_PREFIX: str = "Instruct: Given a request, retrieve passages from earlier conversations and notes that help answer it\nQuery: "

# Offered in Settings, Local model: name to repo, file and download size, from the "embedding" entries of models/models.json.
EMBED_MODELS: dict[str, tuple[str, str, str]] = {name: (item["repo"], item["file"], sizeLabel(item)) for name, item in mediaModels("embedding").items()}

class _Progress:
	"""Stands in for the event queue the downloader writes to: byte counts go to the download window, log lines to the log."""
	def __init__(self, events: EventQueue, progress: Callable[[int, int], None]) -> None:
		self.events: EventQueue = events
		self.progress: Callable[[int, int], None] = progress

	def put(self, event: tuple) -> None:
		if event[0] == "progress":
			self.progress(event[1][0], event[1][1])
		elif event[0] == "log":
			self.events.put(event)

class Embedder:
	def __init__(self, settings: dict, events: EventQueue) -> None:
		self.settings: dict = settings
		self.events: EventQueue = events
		self.proc: subprocess.Popen | None = None
		self.url: str = ""
		self.thread: threading.Thread | None = None
		self.stopping: threading.Event = threading.Event()
		atexit.register(self.stop)

	def start(self) -> None:
		# A thread that was told to stop is on its way out and does not count.
		if self.thread and self.thread.is_alive() and not self.stopping.is_set():
			return
		self.stopping = threading.Event()
		self.thread = threading.Thread(target=self.run, args=(self.stopping,), daemon=True)
		self.thread.start()

	def stop(self) -> None:
		self.stopping.set()
		recall.PENDING.set()
		recall.embedQuery = None
		if self.proc and self.proc.poll() is None:
			self.proc.terminate()
		self.proc = None

	def modelPath(self) -> Path:
		return Path(repoDir(self.settings["models_dir"], self.settings["embed_repo"])).resolve() / self.settings["embed_file"]

	def download(self, progress: Callable[[int, int], None]) -> None:
		"""Fetch the embedding model. Called from the download window the user confirmed, like the voice model."""
		repo: str = self.settings["embed_repo"]
		name: str = self.settings["embed_file"]
		model: Path = self.modelPath()
		files: dict[str, int] = repoFiles(repo)
		if name not in files or model.resolve().parent != Path(repoDir(self.settings["models_dir"], repo)).resolve():
			raise ValueError(f"{name} is not a file of {repo}.")
		model.parent.mkdir(parents=True, exist_ok=True)
		download(f"https://huggingface.co/{repo}/resolve/main/{quote(name)}", str(model), files[name], hfHeaders(), _Progress(self.events, progress))

	def embed(self, texts: list[str], timeout: float) -> numpy.ndarray:
		request: urllib.request.Request = urllib.request.Request(self.url + "/v1/embeddings", data=json.dumps({"input": texts}).encode("utf-8"), headers={"Content-Type": "application/json"})
		with urllib.request.urlopen(request, timeout=timeout) as response:
			data: list[dict] = sorted(json.load(response)["data"], key=lambda item: item["index"])
		vectors: numpy.ndarray = numpy.array([item["embedding"] for item in data], dtype=numpy.float32)
		if vectors.ndim != 2 or len(vectors) != len(texts):
			raise ValueError("The embedding server returned an unexpected answer.")
		return vectors / numpy.maximum(numpy.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)

	def query(self, text: str) -> numpy.ndarray | None:
		"""Vector of a search text. Short timeout: a request never waits long for its memories."""
		if not self.url:
			return None
		# A models.json entry may set its own "query_prefix"; Qwen3 files get theirs by name.
		entry: dict = next((item for item in mediaModels("embedding").values() if item["file"] == self.settings["embed_file"]), {})
		prefix: str = entry["query_prefix"] if isinstance(entry.get("query_prefix"), str) else QUERY_PREFIX if "qwen3-embedding" in self.settings["embed_file"].casefold() else ""
		return self.embed([prefix + text], 3)[0]

	def run(self, stopping: threading.Event) -> None:
		try:
			recall.importLegacy(Path(recall.DB_PATH).parent)
			recall.maintain()
			model: Path = self.modelPath()
			name: str = self.settings["embed_file"]
			if not model.is_file():
				# The window offers the download; until then recall works by words alone.
				return
			# ponytail: waits for the llama.cpp the local model start installs. With no local model ever started there are no vectors, and recall works by words alone.
			while not findServer(self.settings["llama_tag"]):
				if stopping.wait(5):
					return
			server: str = findServer(self.settings["llama_tag"])
			port: int = freePort(self.settings["port"] + 10)
			# -ngl 0 and no device keep it in system RAM. One piece must fit one batch, hence -ub.
			# Qwen3 pools on the last token. Any other model uses the pooling its file names, unless its models.json entry sets "pooling".
			entry: dict = next((item for item in mediaModels("embedding").values() if item["file"] == name), {})
			pooling: str = entry.get("pooling") if entry.get("pooling") in ("mean", "cls", "last") else "last" if "qwen3-embedding" in name.casefold() else ""
			arguments: list[str] = [server, "-m", str(model), "--embedding", *(["--pooling", pooling] if pooling else []), "-ngl", "0", "--device", "none", "-c", "2048", "-b", "2048", "-ub", "2048", "-np", "1", "-t", str(max(2, (os.cpu_count() or 4) // 4)), "--host", "127.0.0.1", "--port", str(port)]
			self.proc = subprocess.Popen(arguments, cwd=os.path.dirname(server), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
			proc: subprocess.Popen = self.proc
			url: str = f"http://127.0.0.1:{port}"
			deadline: float = time.monotonic() + 180
			while True:
				if stopping.is_set() or proc.poll() is not None or time.monotonic() > deadline:
					if not stopping.is_set():
						raise OSError(f"The memory model did not start (exit {proc.poll()}).")
					return
				try:
					with urllib.request.urlopen(url + "/health", timeout=2) as response:
						if response.status == 200:
							break
				except OSError:
					pass
				time.sleep(0.5)
			recall.setModel(name)
			self.url = url
			recall.embedQuery = self.query
			self.events.put(("log", f"Memory: {name} is running on the CPU."))
			while not stopping.is_set() and proc.poll() is None:
				rows: list[tuple[int, str]] = recall.pending(16)
				if not rows:
					recall.PENDING.wait(30)
					continue
				try:
					recall.storeVectors([rowId for rowId, _text in rows], self.embed([text for _rowId, text in rows], 120))
				except (OSError, ValueError, KeyError, TypeError):
					# One piece the model refuses fails the whole batch: find it by embedding one at a time.
					for rowId, text in rows:
						try:
							recall.storeVectors([rowId], self.embed([text], 60))
						except (OSError, ValueError, KeyError, TypeError):
							if proc.poll() is not None or stopping.is_set():
								break
							recall.storeVectors([rowId], None)
		except Exception as error:
			_logs.failure("daedalus", "Memory embedder failed", error)
			self.events.put(("log", f"Memory: vector search is off, words only ({error})."))
		finally:
			self.url = ""
			recall.embedQuery = None
			if self.proc and self.proc.poll() is None:
				self.proc.terminate()
