"""Record the default microphone with the platform's own audio tools and transcribe it with faster-whisper, an optional package."""
import ctypes
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import wave
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import ExitStack
from pathlib import Path

from core.config import HERE, IS_WINDOWS, NO_WINDOW, mediaModels, sizeLabel
from core.downloads import hubDownload, pipInstall
from ui import lang

INSTALL_HINT: str = "Voice input needs faster-whisper. Run: python -m pip install faster-whisper"
WAV: Path = Path(tempfile.gettempdir(), f"daedalus-voice-{os.getpid()}.wav")
# Speech models for Settings, by faster-whisper name: Hugging Face repo and download size. "small" and up are noticeably better for Greek.
# name: (repo, pinned commit, size). Forks of Systran's and mobiuslabsgmbh's faster-whisper conversions, files unchanged.
# Name to repo, pinned revision and size: the "speech" entries of models/models.json.
LISTEN_MODELS: dict[str, tuple[str, str, str]] = {name: (item["repo"], item["revision"], sizeLabel(item)) for name, item in mediaModels("speech").items()}
# Set from Settings; transcribe reloads when it changes.
MODEL: str = "base"
MODEL_DIR: Path = Path(HERE, "models", "whisper")
# Short clips can be detected as an unrelated language; anything outside these is redone as English.
LANGUAGES: tuple[str, ...] = ("en", "el", "es", "de", "fr", "zh", "ar", "sw")
_ALIAS: str = "daedalusvoice"
_lock: threading.Lock = threading.Lock()
_model: object = None
_loaded: str = ""

def linuxRecorder() -> list[str] | None:
	"""A 16 kHz mono WAV recorder command, from ALSA, PipeWire or PulseAudio, or None."""
	if os.environ.get("PULSE_SERVER") and shutil.which("parecord"):
		return ["parecord", "--rate=16000", "--channels=1", "--format=s16le", "--file-format=wav"]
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

class VoiceTurn:
	"""Show partial speech locally and submit only the completed utterance."""
	def __init__(self):
		self.stop: threading.Event = threading.Event()
		self.done: threading.Event = threading.Event()
		self.text: str = ""
		self.error: str = ""
		self.status: str = "Starting"
		self.language: str | None = None
		self.probe: bool = False
		self.window: str | None = None
		self.interrupt: bool = False
		self.interrupted: threading.Event = threading.Event()

	def listen(self, activeWindow: Callable[[], str] | None = None) -> None:
		try:
			import numpy as np

			# Each block lasts 50 ms. Keep the previous quarter second to preserve soft initial consonants.
			rate: int = 16000
			blockSize: int = rate // 20
			blocks: list[bytes] = []
			voiced: int = 0
			quiet: int = 0
			noise: float = 0.002
			early: Future[str] | None = None
			earlyVoiced: int = 0

			def decode(samples: bytes) -> str:
				with tempfile.TemporaryDirectory() as folder:
					path: Path = Path(folder, "turn.wav")
					with wave.open(str(path), "wb") as clip:
						clip.setparams((1, 2, rate, 0, "NONE", "not compressed"))
						clip.writeframes(samples)
					if self.language:
						return transcribe(path, self.language)
					return transcribe(path)

			def preview(samples: bytes, result: Future[str]) -> None:
				try:
					text: str = decode(samples)
					if not self.stop.is_set() and not self.done.is_set():
						self.status = "Listening: " + text[-90:]
					result.set_result(text)
				except Exception as error:
					result.set_exception(error)

			with ExitStack() as resources:
				pulse: bool = bool(not IS_WINDOWS and os.environ.get("PULSE_SERVER") and shutil.which("parec"))
				if pulse:
					import select
					recorder = resources.enter_context(subprocess.Popen(["parec", "--raw", "--rate=16000", "--channels=1", "--format=s16le"], stdout=subprocess.PIPE))
					resources.callback(recorder.kill)
					buffer: bytearray = bytearray()
				else:
					import sounddevice as audio
					stream = resources.enter_context(audio.InputStream(samplerate=rate, channels=1, dtype="int16", blocksize=blockSize))
				self.status = "Listening"
				while not self.stop.is_set():
					if pulse:
						if not select.select([recorder.stdout], [], [], 0.05)[0]:
							continue
						chunk: bytes = os.read(recorder.stdout.fileno(), blockSize * 2 - len(buffer))
						if not chunk:
							raise OSError("PulseAudio microphone stopped. Check the default input.")
						buffer.extend(chunk)
						if len(buffer) < blockSize * 2:
							continue
						data = np.frombuffer(bytes(buffer), dtype="<i2")
						buffer.clear()
					else:
						data, overflow = stream.read(blockSize)
						if overflow:
							raise OSError("Microphone audio dropped. Please restart voice chat.")
					level: float = float(np.linalg.norm(data.astype(np.float32))) / (32768 * blockSize ** 0.5)
					blocks.append(data.tobytes())
					if level > max(0.006, noise * 3):
						voiced += 1
						quiet = 0
						if voiced == 3 and self.probe:
							self.status = "Microphone detected sound."
							return
						if voiced == 3 and self.interrupt and not self.stop.is_set():
							self.interrupted.set()
							hush()
						# Pin the target once, before transcription or approval can change focus.
						if voiced == 3 and activeWindow is not None:
							self.window = activeWindow()
					else:
						quiet += 1
						if not voiced:
							noise = noise * 0.95 + level * 0.05

					if voiced < 3:
						if quiet >= 3:
							voiced = 0
						if len(blocks) > 8:
							blocks.pop(0)
					elif (quiet == 7 or (not quiet and voiced % 40 == 0)) and (early is None or early.done()):
						earlyVoiced = voiced
						early = Future()
						threading.Thread(target=preview, args=(b"".join(blocks), early), daemon=True).start()
					elif quiet >= 16:
						break
					elif len(blocks) >= 60 * 20:
						raise ValueError("No pause detected for 60 seconds. Voice chat stopped without sending.")

			if self.stop.is_set():
				return
			self.status = "Transcribing"
			if early is not None and earlyVoiced == voiced:
				self.text = early.result()
			if not self.text and not self.stop.is_set():
				self.text = decode(b"".join(blocks))
		except Exception as error:
			self.error = str(error) or type(error).__name__
		finally:
			self.done.set()

def transcribe(path: Path, language: str | None = None) -> str:
	"""Speech in path as text. The first call loads the model, downloading it into models/whisper if the download window was skipped."""
	global _model, _loaded
	try:
		from faster_whisper import WhisperModel
	except ImportError:
		raise ValueError(lang.tr(INSTALL_HINT)) from None

	with _lock:
		if _model is None or _loaded != MODEL:
			# The int8 CPU build needs no CUDA libraries and handles a spoken sentence in about a second.
			if not modelReady():
				downloadModel(lambda done, total: None)
			_model = WhisperModel(str(modelFolder()), device="cpu", compute_type="int8")
			_loaded = MODEL
		if language in LANGUAGES:
			return _spoken(path, language)[0]
		heard: tuple[str, str] = _spoken(path, None)
		if heard[1] in LANGUAGES:
			return heard[0]
		return _spoken(path, "en")[0]

def _spoken(path: Path, language: str | None) -> tuple[str, str]:
	"""Text and detected language code; the caller holds _lock."""
	result: tuple = _model.transcribe(str(path), vad_filter=True, beam_size=5, language=language)
	return " ".join(segment.text.strip() for segment in result[0]).strip(), result[1].language

# Speaking uses the voices of the operating system, so it needs no download: Windows speech through PowerShell, espeak on Linux.
# ponytail: system voices, robotic next to a neural model. Add a "voice" kind to models.json when one is wanted.
SPEAK_HINT: str = "Reading aloud needs espeak-ng. Install it with your package manager."
# The text arrives on standard input and the voice and file by environment, so nothing needs quoting.
_SPEAK: str = "[Console]::InputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; if ($env:DAEDALUS_VOICE) { $s.SelectVoice($env:DAEDALUS_VOICE) }; if ($env:DAEDALUS_WAV) { $s.SetOutputToWaveFile($env:DAEDALUS_WAV) }; $s.Speak([Console]::In.ReadToEnd()); $s.Dispose()"
_VOICES: str = "Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }"
SPEAK_LIMIT: int = 6000
_speaker: subprocess.Popen | None = None

def speakCommand() -> list[str] | None:
	if IS_WINDOWS:
		return ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SPEAK]
	path: str | None = shutil.which("espeak-ng") or shutil.which("espeak")
	return [path, "--stdin"] if path else None

def voices() -> list[str]:
	"""Names of the installed Windows voices. Linux reads with the espeak default."""
	if not IS_WINDOWS:
		return []
	try:
		return [line.strip() for line in subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _VOICES], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout.splitlines() if line.strip()]
	except (OSError, subprocess.SubprocessError):
		return []

def speechText(text: str) -> str:
	"""A reply as it should be read out: code blocks named instead of spelled, links by their words, markdown signs dropped."""
	text = re.sub(r"```.*?(?:```|$)", " Code block. ", text, flags=re.S)
	text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
	text = re.sub(r"https?://\S+", "link", text)
	text = re.sub(r"[*_#`>|~]+", " ", text)
	return " ".join(text.split())[:SPEAK_LIMIT]

def speaking() -> bool:
	process: subprocess.Popen | None = _speaker
	return process is not None and process.poll() is None

def hush() -> None:
	"""Stop what is being read out, if anything."""
	global _speaker
	if _speaker is not None and _speaker.poll() is None:
		_speaker.kill()
	_speaker = None

def speak(text: str, voice: str = "", target: Path | None = None, stop: threading.Event | None = None) -> None:
	"""Read text out and return at once; with target, write it to that WAV file instead and return when it is written."""
	global _speaker
	command: list[str] | None = speakCommand()
	if command is None:
		raise ValueError(lang.tr(SPEAK_HINT))
	text = speechText(text)
	if not text:
		raise ValueError("There is nothing to read out.")
	environment: dict[str, str] = {**os.environ, "DAEDALUS_VOICE": voice, "DAEDALUS_WAV": str(target or "")}
	if not IS_WINDOWS:
		command += (["-v", voice] if voice else []) + (["-w", str(target)] if target else [])
	process: subprocess.Popen = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE if target else subprocess.DEVNULL, env=environment, creationflags=NO_WINDOW)
	process.stdin.write(text.encode("utf-8"))
	process.stdin.close()
	if target is None:
		hush()
		_speaker = process
		return
	while process.poll() is None:
		if stop is not None and stop.wait(0.1):
			process.kill()
			raise ValueError("Stopped.")
	if process.returncode or not target.is_file():
		raise ValueError("The speech could not be written: " + (process.stderr.read().decode("utf-8", "replace").strip()[:300] or "the voice gave no sound."))
