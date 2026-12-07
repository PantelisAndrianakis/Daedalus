"""Record the default microphone with the platform's own audio tools and transcribe it with faster-whisper, an optional package."""
import ctypes
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from core.config import HERE, IS_WINDOWS
from core.downloads import hubDownload, pipInstall

INSTALL_HINT: str = "Voice input needs faster-whisper. Run: python -m pip install faster-whisper"
WAV: Path = Path(tempfile.gettempdir(), f"daedalus-voice-{os.getpid()}.wav")
# Speech models for Settings, by faster-whisper name: Hugging Face repo and download size. "small" and up are noticeably better for Greek.
# name: (repo, pinned commit, size). Forks of Systran's and mobiuslabsgmbh's faster-whisper conversions, files unchanged.
LISTEN_MODELS: dict[str, tuple[str, str, str]] = {
	"tiny": ("MobiusDevelopment/Whisper-Tiny-CT2", "0d35bfbc2a61616075fefc7f9c5654ed554690ca", "75 MB"),
	"base": ("MobiusDevelopment/Whisper-Base-CT2", "56cbbbb5ca5b71d36d0e8a123a0d6d4a1ffe2522", "145 MB"),
	"small": ("MobiusDevelopment/Whisper-Small-CT2", "0cb3244ce7fcbe0fdc7e22639ed2e8800337a9f7", "485 MB"),
	"medium": ("MobiusDevelopment/Whisper-Medium-CT2", "0ea466443768ee2a1fe588b0dfafeb985c960cff", "1.5 GB"),
	"large-v3-turbo": ("MobiusDevelopment/Whisper-Large-v3-Turbo-CT2", "961f0748477f54ae5af569398d6b51eed480a8ff", "1.6 GB"),
}
# Set from Settings; transcribe reloads when it changes.
MODEL: str = "base"
MODEL_DIR: Path = Path(HERE, "models", "whisper")
# Short clips can be detected as an unrelated language; anything outside these is redone as English.
LANGUAGES: tuple[str, ...] = ("en", "el")
_ALIAS: str = "daedalusvoice"
_lock: threading.Lock = threading.Lock()
_model: object = None
_loaded: str = ""

def linuxRecorder() -> list[str] | None:
	"""A 16 kHz mono WAV recorder command, from ALSA, PipeWire or PulseAudio, or None."""
	for name, arguments in (("arecord", ["-q", "-f", "S16_LE", "-r", "16000", "-c", "1"]), ("pw-record", ["--rate", "16000", "--channels", "1", "--format", "s16"]), ("parecord", ["--rate=16000", "--channels=1", "--format=s16le", "--file-format=wav"])):
		path: str | None = shutil.which(name)
		if path:
			return [path, *arguments]
	return None

def available() -> bool:
	return IS_WINDOWS or linuxRecorder() is not None

def installed() -> bool:
	import importlib.util

	return importlib.util.find_spec("faster_whisper") is not None

def modelFolder() -> Path:
	"""Where MODEL's pinned snapshot sits in models/whisper, in the Hugging Face cache layout."""
	repo, revision, size = LISTEN_MODELS[MODEL]
	return MODEL_DIR / f"models--{repo.replace('/', '--')}" / "snapshots" / revision

def modelReady() -> bool:
	return (modelFolder() / "model.bin").is_file()

def install(report: Callable[[str], None]) -> None:
	pipInstall(["faster-whisper"], report)

def downloadModel(report: Callable[[int, int], None]) -> None:
	"""Fetch MODEL into models/whisper: the same files as faster_whisper's download_model, which hard-codes a silent bar."""
	hubDownload(LISTEN_MODELS[MODEL][0], report, revision=LISTEN_MODELS[MODEL][1], cache_dir=str(MODEL_DIR), allow_patterns=["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"])

def _mci(command: str) -> None:
	winmm: ctypes.WinDLL = ctypes.windll.winmm
	code: int = winmm.mciSendStringW(command, None, 0, None)
	if code:
		text: ctypes.Array = ctypes.create_unicode_buffer(256)
		winmm.mciGetErrorStringW(code, text, 256)
		raise OSError(text.value or f"Recording failed with MCI error {code}.")

class Recorder:
	"""Call start and stop from the same thread: on Windows the MCI alias belongs to the thread that opened it."""
	def __init__(self):
		self.process: subprocess.Popen | None = None

	def start(self) -> None:
		WAV.unlink(missing_ok=True)
		if IS_WINDOWS:
			try:
				_mci(f"open new type waveaudio alias {_ALIAS}")
				# Drivers differ in which sample rates MCI may set; Whisper resamples any rate, so only depth and channels are fixed.
				_mci(f"set {_ALIAS} bitspersample 16")
				_mci(f"set {_ALIAS} channels 1")
				_mci(f"set {_ALIAS} alignment 2")
				_mci(f"record {_ALIAS}")
			except OSError:
				self.cancel()
				raise
			return

		command: list[str] | None = linuxRecorder()
		if command is None:
			raise OSError("No recorder found. Install alsa-utils, pipewire or pulseaudio-utils.")
		self.process = subprocess.Popen([*command, str(WAV)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

	def stop(self) -> Path:
		if IS_WINDOWS:
			try:
				_mci(f"stop {_ALIAS}")
				_mci(f'save {_ALIAS} "{WAV}"')
			finally:
				self.cancel()
		elif self.process is not None:
			# SIGINT lets the recorder finish the WAV header; a kill would leave a broken file.
			self.process.send_signal(signal.SIGINT)
			try:
				self.process.wait(timeout=5)
			except subprocess.TimeoutExpired:
				self.process.kill()
			self.process = None
		if not WAV.is_file() or WAV.stat().st_size <= 44:
			raise OSError("Nothing was recorded. Check the default microphone.")
		return WAV

	def cancel(self) -> None:
		if IS_WINDOWS:
			ctypes.windll.winmm.mciSendStringW(f"close {_ALIAS}", None, 0, None)
		elif self.process is not None:
			self.process.kill()
			self.process = None

def transcribe(path: Path) -> str:
	"""Speech in path as text. The first call loads the model, downloading it into models/whisper if the download window was skipped."""
	global _model, _loaded
	try:
		from faster_whisper import WhisperModel
	except ImportError:
		raise ValueError(INSTALL_HINT) from None

	with _lock:
		if _model is None or _loaded != MODEL:
			# The int8 CPU build needs no CUDA libraries and handles a spoken sentence in about a second.
			if not modelReady():
				downloadModel(lambda done, total: None)
			_model = WhisperModel(str(modelFolder()), device="cpu", compute_type="int8")
			_loaded = MODEL
		heard: tuple[str, str] = _spoken(path, None)
		if heard[1] in LANGUAGES:
			return heard[0]
		return _spoken(path, "en")[0]

def _spoken(path: Path, language: str | None) -> tuple[str, str]:
	"""Text and detected language code; the caller holds _lock."""
	result: tuple = _model.transcribe(str(path), vad_filter=True, beam_size=5, language=language)
	return " ".join(segment.text.strip() for segment in result[0]).strip(), result[1].language
