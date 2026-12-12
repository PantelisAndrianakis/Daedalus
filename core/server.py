"""Manage llama.cpp releases, server requests and performance probes."""
import hashlib
import json
import os
import shlex
import socket
import subprocess
import tarfile
import threading
import time
import urllib.request
from collections.abc import Callable
import zipfile

from tools import _logs

from core.config import AUTO_PRESET, COMMON_ARGS, EventQueue, IS_WINDOWS, LLAMA_DIR, MTP_ARGS, NO_WINDOW, PRESETS, SERVER_NAME, saveSettings
from core.downloads import download
from core.models import ensureModel, ggufContextLength, ggufNumber, repoDir
from core.system import SYSTEM
from ui import lang

# Server address; setPort() changes it to the port in Settings.
BASE_URL: str = "http://127.0.0.1:8080"

BENCH_PROMPTS: list[str] = [
	"Write a Python function that merges two sorted lists, with a short explanation.",
	"Explain how a hash map works in about 200 words.",
	"Write 8 sentences about the history of the printing press.",
]

def setPort(port: int) -> None:
	global BASE_URL
	BASE_URL = f"http://127.0.0.1:{port}"

def llamaAssets(tag: str) -> list[str]:
	"""CUDA builds of llama.cpp release <tag>: Windows zips or Linux tarballs."""
	if IS_WINDOWS:
		return [f"llama-{tag}-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"]
	return [f"llama-{tag}-bin-ubuntu-cuda-12.8-x64.tar.gz", f"cudart-llama-{tag}-bin-ubuntu-cuda-12.8-x64.tar.gz"]

def findServer(tag: str) -> str:
	"""Path of llama-server inside llama.cpp/<tag> (archives may unpack into a subfolder), or ''."""
	for folder, _dirs, files in os.walk(os.path.join(LLAMA_DIR, tag)):
		if SERVER_NAME in files:
			return os.path.join(folder, SERVER_NAME)
	return ""

def releaseAssets(tag: str, repo: str = "ggml-org/llama.cpp") -> dict[str, tuple[int, str]]:
	"""Size and SHA-256 of every file in a GitHub release of repo, as GitHub publishes them ('' when it has none)."""
	request: urllib.request.Request = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers={"Accept": "application/vnd.github+json", "User-Agent": "Daedalus"})
	try:
		with urllib.request.urlopen(request, timeout=60) as response:
			assets: list[dict] = json.load(response)["assets"]
	except urllib.error.HTTPError as e:
		raise RuntimeError(f"{repo} release {tag} not found on GitHub ({e.code})") from e
	return {asset["name"]: (asset["size"], (asset.get("digest") or "").removeprefix("sha256:")) for asset in assets}

def sha256File(path: str) -> str:
	digest: hashlib._Hash = hashlib.sha256()
	with open(path, "rb") as f:
		for block in iter(lambda: f.read(1 << 20), b""):
			digest.update(block)
	return digest.hexdigest()

def ensureLlama(tag: str, log: EventQueue) -> None:
	"""Download, verify, then extract llama.cpp <tag>. Nothing is extracted until every file matches GitHub's SHA-256."""
	if findServer(tag):
		return
	assets: dict[str, tuple[int, str]] = releaseAssets(tag)
	folder: str = os.path.join(LLAMA_DIR, tag)
	os.makedirs(folder, exist_ok=True)
	for name in llamaAssets(tag):
		if name not in assets:
			raise RuntimeError(f"{name} is not in llama.cpp release {tag}; the release may name its files differently")
		archive: str = os.path.join(folder, name)
		download(f"https://github.com/ggml-org/llama.cpp/releases/download/{tag}/{name}", archive, assets[name][0], {}, log)
		expected: str = assets[name][1]
		if not expected:
			log.put(("log", f"WARNING: GitHub publishes no SHA-256 for {name}; it is not verified"))
		elif sha256File(archive) != expected:
			os.remove(archive)
			raise RuntimeError(f"{name} failed its SHA-256 check and was deleted. Press Start to download it again.")
		else:
			log.put(("log", f"{name}: SHA-256 verified"))
	for name in llamaAssets(tag):
		archive = os.path.join(folder, name)
		if name.endswith(".zip"):
			with zipfile.ZipFile(archive) as z:
				z.extractall(folder)
		else:
			with tarfile.open(archive) as t:
				t.extractall(folder)
		os.remove(archive)
	if not IS_WINDOWS:
		os.chmod(findServer(tag), 0o755)
	log.put(("log", f"llama.cpp {tag} ready"))

def serverArgs(settings: dict) -> list[str]:
	folder: str = repoDir(settings["models_dir"], settings["repo"])
	sizeFlag: str = "-fitc" if settings["preset"] == AUTO_PRESET else "-c"
	args: list[str] = [findServer(settings["llama_tag"]), "-m", os.path.join(folder, settings["model_file"]), sizeFlag, str(settings["ctx"])]
	if settings["mmproj_file"] and settings["load_vision"]:
		args += ["--mmproj", os.path.join(folder, settings["mmproj_file"])]
	lora: str = settings["lora_file"] if os.path.isabs(settings["lora_file"]) else os.path.join(folder, settings["lora_file"])
	# A missing file is left out, so a moved adapter does not keep the model from starting.
	if settings["lora_file"] and os.path.isfile(lora):
		args += ["--lora", lora]
	presetArgs: list[str] = shlex.split(settings["preset_args"], posix=False)
	extraArgs: list[str] = shlex.split(settings["extra_args"], posix=False)
	# The MTP switch only acts on a model that has the layer, and never beside a --spec-type the preset or the extra arguments already give.
	if settings["mtp"] and "--spec-type" not in presetArgs + extraArgs and ggufNumber(args[2], "nextn_predict_layers") > 0:
		presetArgs += MTP_ARGS
	if settings["threads"] > 0:
		args += ["-t", str(settings["threads"])]
	elif "--cpu-moe" in presetArgs:
		args += ["-t", str(SYSTEM.get("cores", 8))]  # Experts run on the CPU: one thread per physical core
	sampling: list[str] = ["--temp", str(settings["temperature"]), "--top-p", str(settings["top_p"]), "--top-k", str(settings["top_k"]), "--min-p", str(settings["min_p"]), "--presence-penalty", str(settings["presence_penalty"])]
	server: list[str] = ["-ctk", settings["kv_cache"], "-ctv", settings["kv_cache"], "--port", str(settings["port"])]
	return args + presetArgs + COMMON_ARGS + server + sampling + extraArgs

def postJson(path: str, body: dict, timeout: float) -> dict:
	with urllib.request.urlopen(urllib.request.Request(BASE_URL + path, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}), timeout=timeout) as response:
		return json.load(response)

def serverReady() -> bool:
	try:
		with urllib.request.urlopen(BASE_URL + "/health", timeout=2) as response:
			return response.status == 200
	except OSError:
		return False

def freePort(port: int) -> int:
	"""The first port from this one up that nothing listens on, so another program on 8080 is never mistaken for our server."""
	for candidate in range(port, port + 100):
		with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
			try:
				probe.bind(("127.0.0.1", candidate))
				return candidate
			except OSError:
				continue
	raise OSError(f"ports {port} to {port + 99} are all in use")

def serverContext(capabilities: dict | None = None) -> int:
	"""The context the running server actually loaded (under Auto, fit's choice, not the minimum in Settings)."""
	with urllib.request.urlopen(BASE_URL + "/props", timeout=30) as response:
		props: dict = json.load(response)
		if capabilities is not None:
			capabilities.clear()
			if isinstance(props.get("chat_template_caps"), dict):
				capabilities.update(props["chat_template_caps"])
		return props["default_generation_settings"]["n_ctx"]

def probeSpeed(settings: dict) -> tuple[int, float]:
	"""Start a server with these settings and return (context it chose, generation tok/s); (0, 0.0) if it fails. Stops it after."""
	args: list[str] = serverArgs(settings)
	proc: subprocess.Popen = subprocess.Popen(args, cwd=os.path.dirname(args[0]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
	try:
		started: float = time.time()
		while proc.poll() is None and not serverReady() and time.time() - started < 600:
			time.sleep(1)
		if proc.poll() is not None or not serverReady():
			return (0, 0.0)
		context: int = serverContext()
		speeds: list[float] = []
		# The first prompt warms up the disk and caches and is not counted.
		for prompt in [BENCH_PROMPTS[0]] + BENCH_PROMPTS:
			speeds.append(postJson("/v1/chat/completions", {"messages": [{"role": "user", "content": prompt}], "max_tokens": 200}, 600).get("timings", {}).get("predicted_per_second", 0.0))
		return (context, sum(speeds[1:]) / len(BENCH_PROMPTS))
	finally:
		proc.terminate()
		proc.wait(timeout=60)

def benchmarkLine(t: dict) -> str:
	line: str = f"gen {t.get('predicted_per_second', 0):.1f} tok/s, prompt {t.get('prompt_per_second', 0):.0f} tok/s, {t.get('predicted_n', 0)} tokens"
	if t.get("draft_n"):
		line += f", MTP accepted {t.get('draft_n_accepted', 0)}/{t['draft_n']} ({100 * t.get('draft_n_accepted', 0) / t['draft_n']:.0f}%)"
	return line

class ServerControls:
	def start(self) -> None:
		if self.proc and self.proc.poll() is None:
			self.write("Already running.")
			return
		self.prepareModel(self.startWorker)

	def apply(self) -> None:
		"""Save the Settings tab; a running server restarts so the new settings take effect."""
		self.saveFromUi()
		if not (self.proc and self.proc.poll() is None):
			self.write("Settings saved. They are used at the next Start.")
			return
		self.write("Settings saved. Restarting the server with them...")
		self.prepareModel(self.startWorker, restart=True)

	def usePort(self) -> None:
		"""Move to the next free port if the one in Settings is taken; Settings keeps the preferred port."""
		self.preferredPort: int = self.settings["port"]
		port: int = freePort(self.preferredPort)
		if port != self.preferredPort:
			self.events.put(("log", f"Port {self.settings['port']} is used by another program, using {port} instead."))
		self.settings["port"] = port
		setPort(port)

	def startWorker(self) -> None:
		"""Start the server; if a new llama.cpp release fails to install or start, go back to the last one that worked."""
		self.usePort()
		self.stopEvent.clear()
		ensureModel(self.settings, self.events)
		tag: str = self.settings["llama_tag"]
		fallback: str = self.settings["last_good_llama"]
		try:
			ensureLlama(tag, self.events)
			failure: str = self.launch()
		except Exception as e:
			_logs.failure("server", "Installation or launch failed", e)
			failure = f"llama.cpp {tag} could not be installed: {e}"
		if not failure:
			if tag != fallback:
				self.settings["last_good_llama"] = tag
				saveSettings(dict(self.settings, port=self.preferredPort))
			return
		# Stop pressed while loading, or nothing older to go back to: report and stay put.
		if self.stopEvent.is_set() or not fallback or fallback == tag or not findServer(fallback):
			self.events.put(("status", failure))
			return
		self.events.put(("log", f"{failure}. Going back to llama.cpp {fallback}, the last release that worked."))
		_logs.record("server", "Retrying previous server release")
		self.settings["llama_tag"] = fallback
		saveSettings(dict(self.settings, port=self.preferredPort))
		self.events.put(("llama_tag", fallback))
		failure = self.launch()
		if failure:
			self.events.put(("status", failure))

	def launch(self) -> str:
		"""Run llama-server with the current settings until it is ready (returns '') or exits (returns why)."""
		args: list[str] = serverArgs(self.settings)
		self.events.put(("log", f"Model trained context: {ggufContextLength(args[2]):,} tokens"))
		self.events.put(("log", "> " + subprocess.list2cmdline(args)))
		_logs.record("server", "Loading model")
		self.events.put(("status", lang.tr("Loading model...")))
		self.proc = subprocess.Popen(args, cwd=os.path.dirname(args[0]), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
		threading.Thread(target=self.readOutput, args=(self.proc,), daemon=True).start()
		while True:
			exitCode: int | None = self.proc.poll()
			if exitCode is not None or serverReady():
				break
			time.sleep(1)
		if exitCode is not None:
			return lang.tr("llama.cpp {0} exited ({1}) before it was ready, see the log in Settings").format(self.settings['llama_tag'], exitCode)
		self.toolCapabilities: dict = {}
		self.contextSize = serverContext(self.toolCapabilities)
		_logs.record("server", f"Ready context={self.contextSize:d}")
		self.events.put(("status", lang.tr("Running {0}, context {1} (llama.cpp {2})").format(self.settings['model_file'], f"{self.contextSize:,}", self.settings['llama_tag'])))
		return ""

	def readOutput(self, proc: subprocess.Popen) -> None:
		for line in proc.stdout:
			_logs.serverLine(line)
			self.events.put(("log", line))
		code: int = proc.wait()
		if code and not self.stopEvent.is_set() and not self.serverPaused:
			_logs.failure("server", f"Unexpected exit code={code:d}")
		else:
			_logs.record("server", f"Exited code={code:d}")

	def whileUnloaded(self, work: Callable[[], object]) -> object:
		"""Run work with llama-server stopped, so its VRAM and RAM are free, then load the selected model again. Called from a chat worker thread."""
		if not (self.proc and self.proc.poll() is None):
			return work()
		self.serverPaused = True
		_logs.record("server", "Unloading for image or video generation")
		self.events.put(("status", lang.tr("Unloading the chat model to free the GPU...")))
		self.proc.terminate()
		self.proc.wait(timeout=30)
		try:
			return work()
		finally:
			# launch, not startWorker: startWorker clears stopEvent, which would undo a Stop pressed while drawing.
			failure: str = self.launch()
			self.serverPaused = False
			if failure:
				self.events.put(("status", failure))

	def stop(self) -> None:
		if self.pendingSend:
			self.stopGenerating()
		self.stopEvent.set()
		if self.proc and self.proc.poll() is None:
			_logs.record("server", "Stop requested")
			self.proc.terminate()
			self.proc.wait(timeout=30)
		self.events.put(("status", "Stopped"))

	def benchmark(self) -> None:
		if not serverReady():
			self.write("Start the server first.")
			return
		self.runTask(self.benchmarkWorker)

	def benchmarkWorker(self) -> None:
		"""Two passes over the prompts; only the second counts, so disk and cache warm-up do not skew it."""
		self.events.put(("status", lang.tr("Benchmarking...")))
		speeds: list[float] = []
		for passNo in (1, 2):
			for prompt in BENCH_PROMPTS:
				t: dict = postJson("/v1/chat/completions", {"messages": [{"role": "user", "content": prompt}], "max_tokens": 400}, 600).get("timings", {})
				if passNo == 2:
					speeds.append(t.get("predicted_per_second", 0.0))
				self.events.put(("log", f"BENCH pass {passNo}: " + benchmarkLine(t)))
		average: float = sum(speeds) / len(speeds)
		self.events.put(("log", f"BENCH {self.preset.get()}: average {average:.1f} tok/s (pass 2)"))
		self.events.put(("status", lang.tr("Average {0} tok/s").format(f"{average:.1f}")))

	def optimize(self) -> None:
		if self.busy:
			self.write("Busy, wait for the current task.")
			return
		self.prepareModel(self.optimizeWorker, restart=True)

	def optimizeWorker(self) -> None:
		"""Try Auto at rising minimum contexts, keep the largest context within optimize_keep percent of the fastest, then start it."""
		self.usePort()
		ensureLlama(self.settings["llama_tag"], self.events)
		ensureModel(self.settings, self.events)
		trained: int = ggufContextLength(serverArgs(self.settings)[2]) or 262144
		floors: list[int] = sorted({4096} | {floor for floor in (32768, 131072, 262144, trained) if floor <= trained})
		results: list[tuple[int, int, float]] = []
		for index, floor in enumerate(floors, 1):
			self.events.put(("status", lang.tr("Optimizing {0}/{1}: minimum context {2}").format(index, len(floors), f"{floor:,}")))
			probe: tuple[int, float] = probeSpeed(dict(self.settings, preset=AUTO_PRESET, ctx=floor, preset_args=" ".join(PRESETS[AUTO_PRESET][0])))
			self.events.put(("log", f"OPTIMIZE minimum {floor:,}: " + (f"context {probe[0]:,} at {probe[1]:.1f} tok/s" if probe[0] else "failed to load")))
			if probe[0]:
				results.append((floor, probe[0], probe[1]))
		if not results:
			self.events.put(("status", lang.tr("Optimize failed, see the log")))
			return
		fastest: float = max(result[2] for result in results)
		target: float = self.settings["optimize_keep"] / 100 * fastest
		best: tuple[int, int, float] = max((result for result in results if result[2] >= target), key=lambda result: result[1])
		larger: list[tuple[int, int, float]] = [result for result in results if result[1] > best[1]]
		# The coarse sizes jump far (96K to 128K); halve the gap to the first size that was too slow, twice.
		high: int = min(result[1] for result in larger) if larger else 0
		for step in (1, 2):
			middle: int = (best[1] + high) // 2 // 1024 * 1024
			if not high or middle <= best[1]:
				break
			self.events.put(("status", lang.tr("Optimizing, refining {0}/2: minimum context {1}").format(step, f"{middle:,}")))
			probe = probeSpeed(dict(self.settings, preset=AUTO_PRESET, ctx=middle, preset_args=" ".join(PRESETS[AUTO_PRESET][0])))
			self.events.put(("log", f"OPTIMIZE minimum {middle:,}: " + (f"context {probe[0]:,} at {probe[1]:.1f} tok/s" if probe[0] else "failed to load")))
			if probe[0] and probe[1] >= target:
				best = (middle, probe[0], probe[1])
			else:
				high = middle
		self.events.put(("log", f"OPTIMIZE picked context {best[1]:,} at {best[2]:.1f} tok/s (fastest was {fastest:.1f}, target {target:.1f}). Lower 'Optimize keeps %' for more context, or turn off vision to free about 0.6 GB."))
		# Save the context it really got, not the floor that produced it, so Settings shows the real number.
		self.events.put(("optimized", best[1]))
		self.settings |= {"preset": AUTO_PRESET, "ctx": best[1], "preset_args": " ".join(PRESETS[AUTO_PRESET][0])}
		saveSettings(dict(self.settings, port=self.preferredPort))
		self.startWorker()
