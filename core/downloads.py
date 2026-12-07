"""Download files with retries and resume support."""
import http.client
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable

from core.config import EventQueue

DOWNLOAD_ATTEMPTS: int = 5
# Left free after a download, so the system and other programs keep room to work.
SPARE_BYTES: int = 1_000_000_000

def download(url: str, dest: str, size: int, headers: dict[str, str], log: EventQueue) -> None:
	"""Download url to dest, resuming from dest.part. Skips when dest already has the expected size. Retries dropped connections."""
	if os.path.exists(dest) and (size == 0 or os.path.getsize(dest) == size):
		log.put(("log", f"Already have {os.path.basename(dest)}"))
		return
	os.makedirs(os.path.dirname(dest), exist_ok=True)
	for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
		try:
			downloadOnce(url, dest, size, headers, log)
			return
		except (OSError, http.client.HTTPException) as e:
			if attempt == DOWNLOAD_ATTEMPTS:
				raise
			log.put(("log", f"Download of {os.path.basename(dest)} interrupted ({e}). Resuming in {5 * attempt} s, attempt {attempt + 1} of {DOWNLOAD_ATTEMPTS}."))
			time.sleep(5 * attempt)

def downloadOnce(url: str, dest: str, size: int, headers: dict[str, str], log: EventQueue) -> None:
	part: str = dest + ".part"
	done: int = os.path.getsize(part) if os.path.exists(part) else 0
	if size and done == size:
		os.replace(part, dest)  # Finished earlier but not renamed: a range request would fail with 416.
		return
	with urllib.request.urlopen(urllib.request.Request(url, headers=headers | ({"Range": f"bytes={done}-"} if done else {})), timeout=60) as response:
		if done and response.status != 206:
			done = 0  # server ignored the range: start over
		total: int = size if size else done + int(response.headers.get("Content-Length", 0))
		# Only the bytes still missing count, so a resumed download is not refused for what it already has.
		# RuntimeError, not OSError: download() retries OSError, and waiting does not free disk space.
		free: int = shutil.disk_usage(os.path.dirname(dest)).free
		if total - done + SPARE_BYTES > free:
			raise RuntimeError(f"{os.path.basename(dest)} needs {(total - done + SPARE_BYTES) / 1e9:.1f} GB of free disk space; {free / 1e9:.1f} GB is free. Free some space and try again.")
		log.put(("log", f"Downloading {os.path.basename(dest)} ({total / 1e9:.2f} GB, resuming at {done / 1e9:.2f} GB)"))
		started: float = time.time()
		startBytes: int = done
		with open(part, "ab" if done else "wb") as f:
			while True:
				chunk: bytes = response.read(4 * 1024 * 1024)
				if not chunk:
					break
				f.write(chunk)
				done += len(chunk)
				log.put(("progress", (done, total, (done - startBytes) / max(time.time() - started, 0.001), os.path.basename(dest))))
	if total and done < total:
		raise OSError(f"connection closed at {done / 1e9:.2f} of {total / 1e9:.2f} GB")
	if size and os.path.getsize(part) != size:
		raise RuntimeError(f"{os.path.basename(dest)}: got {os.path.getsize(part)} bytes, expected {size}")
	os.replace(part, dest)

def hubDownload(repo: str, report: Callable[[int, int], None], **options) -> str:
	"""snapshot_download a Hugging Face repo, reporting downloaded and total bytes at most ten times a second."""
	import io

	import huggingface_hub
	import huggingface_hub.constants
	from tqdm import tqdm

	class Progress(tqdm):
		# A plain tqdm subclass receives huggingface_hub 1.x's aggregated byte counter; older hubs simply report nothing.
		shown: float = 0.0

		def __init__(self, *args, **kwargs):
			# The bar writes nowhere: under pythonw there is no stderr to draw on.
			kwargs["file"] = io.StringIO()
			super().__init__(*args, **kwargs)

		def update(self, n: int = 1) -> bool | None:
			result: bool | None = super().update(n)
			if self.unit == "B" and self.total and time.monotonic() - Progress.shown >= 0.1:
				Progress.shown = time.monotonic()
				report(int(self.n), int(self.total))
			return result

	# Xet transfers report a large file's bytes only at the end, so plain HTTP keeps the bar moving.
	huggingface_hub.constants.HF_HUB_DISABLE_XET = True
	# A dry run lists every file with its size and whether it is still missing, so only the missing bytes count.
	missing: int = sum(file.file_size or 0 for file in huggingface_hub.snapshot_download(repo, dry_run=True, tqdm_class=Progress, **options) if file.will_download)
	folder: str = options.get("local_dir") or options.get("cache_dir") or huggingface_hub.constants.HF_HUB_CACHE
	os.makedirs(folder, exist_ok=True)
	free: int = shutil.disk_usage(folder).free
	if missing + SPARE_BYTES > free:
		raise RuntimeError(f"{repo} needs {(missing + SPARE_BYTES) / 1e9:.1f} GB of free disk space; {free / 1e9:.1f} GB is free. Free some space and try again.")
	return huggingface_hub.snapshot_download(repo, tqdm_class=Progress, **options)

def pipInstall(arguments: list[str], report: Callable[[str], None]) -> None:
	"""pip-install into this Python, passing each output line to report."""
	process: subprocess.Popen = subprocess.Popen([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
	last: str = ""
	for line in process.stdout:
		text: str = line.strip()
		if text:
			last = text
			report(text)
	if process.wait():
		raise OSError(f"pip could not install {arguments[-1]}: {last}")

	import importlib

	importlib.invalidate_caches()
