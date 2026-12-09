import atexit
import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

from .coding_tools import Cancelled

VERSIONS: tuple[str, ...] = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# Servers left running, most recently used last: (chat session, server name) to its process.
_live: dict[tuple[str, str], "_Server"] = {}
_lock: threading.Lock = threading.Lock()

class _Server:
	"""One running MCP server, speaking newline-delimited JSON-RPC over its standard input and output."""

	def __init__(self, command: list[str], directory: Path, stop: threading.Event):
		environment: dict[str, str] = {}
		for key in ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"):
			if key in os.environ:
				environment[key] = os.environ[key]

		self.command: list[str] = command
		self.number: int = 0
		# Set by close: a killed process can still report as running for a moment.
		self.closed: bool = False
		# One request at a time: replies are matched to the request by reading in order.
		self.busy: threading.Lock = threading.Lock()
		self.lines: queue.Queue = queue.Queue()
		self.process: subprocess.Popen = subprocess.Popen(command, cwd=directory, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
		threading.Thread(target=self.read, daemon=True).start()
		try:
			if self.call("initialize", {"protocolVersion": VERSIONS[0], "capabilities": {}, "clientInfo": {"name": "Daedalus", "version": "1"}}, stop).get("protocolVersion") not in VERSIONS:
				raise ValueError("Unsupported MCP version.")
			self.send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
		except BaseException:
			self.close()
			raise

	def read(self) -> None:
		for line in self.process.stdout:
			self.lines.put(line)
		# End of output: the server exited.
		self.lines.put(b"")

	def send(self, message: dict) -> None:
		try:
			self.process.stdin.write(json.dumps(message).encode() + b"\n")
			self.process.stdin.flush()
		except OSError as error:
			raise ValueError("MCP server closed without a response.") from error

	def call(self, method: str, params: dict, stop: threading.Event) -> dict:
		"""Send one request and wait up to 30 seconds for its reply. A stop, a timeout or a broken reply ends the server, since its state is unknown after that."""
		with self.busy:
			self.number += 1
			deadline: float = time.monotonic() + 30
			try:
				self.send({"jsonrpc": "2.0", "id": self.number, "method": method, "params": params})
				while True:
					if stop.is_set():
						raise Cancelled("Stopped.")
					if time.monotonic() >= deadline:
						raise TimeoutError("MCP server timed out.")
					try:
						line: bytes = self.lines.get(timeout=0.1)
					except queue.Empty:
						continue
					if not line:
						raise ValueError("MCP server closed without a response.")

					reply: dict = json.loads(line)
					if "method" in reply:
						# The server asking the client: only ping is supported.
						if "id" in reply:
							answer: dict = {"jsonrpc": "2.0", "id": reply["id"]}
							if reply["method"] == "ping":
								answer["result"] = {}
							else:
								answer["error"] = {"code": -32601, "message": "Unsupported method"}
							self.send(answer)
						continue

					if reply.get("jsonrpc") != "2.0" or reply.get("id") != self.number:
						raise ValueError("Unexpected MCP response.")
					if "error" in reply:
						# The server answered properly, so it stays up.
						return {"error": reply["error"]}
					return {"result": reply["result"]} if method != "initialize" else reply["result"]
			except BaseException:
				self.close()
				raise

	def close(self) -> None:
		self.closed = True
		if self.process.poll() is None:
			try:
				self.process.kill()
			except OSError:
				pass

def shutdown() -> None:
	"""Stop every running server. Runs when Daedalus exits."""
	with _lock:
		for server in _live.values():
			server.close()
		_live.clear()

atexit.register(shutdown)

def request(args: dict, stop: threading.Event) -> str:
	config: Path = Path.home() / ".daedalus" / "mcp.json"
	resolved: Path = config.resolve()
	if resolved != config or resolved.is_relative_to(Path.cwd().resolve()) or resolved.is_relative_to(Path(__file__).resolve().parents[1]):
		raise ValueError("Use a trusted MCP configuration outside the workspace without links.")

	if not config.is_file():
		return f"No MCP servers configured. Configure {config}."

	servers: dict = json.loads(config.read_text(encoding="utf-8-sig"))["mcpServers"]
	if "server" not in args:
		return json.dumps(list(servers))

	server: str = args["server"]
	if server not in servers:
		raise ValueError("Unknown MCP server.")

	entry: dict = servers[server]
	executable: Path = Path(entry["command"])
	options: list[str] = entry.get("args", [])
	if not executable.is_absolute() or not executable.is_file() or not isinstance(options, list) or not all(isinstance(option, str) for option in options):
		raise ValueError("Configure an absolute executable path and a list of string arguments.")

	method: str = "tools/list"
	params: dict = {}
	if "tool" in args:
		method = "tools/call"
		arguments: dict = json.loads(args["arguments"])
		if not isinstance(arguments, dict) or not args["tool"].strip():
			raise ValueError("Provide a tool name and a JSON object.")

		params = {"name": args["tool"], "arguments": arguments}
	elif "cursor" in args:
		params["cursor"] = args["cursor"]

	# A chat keeps its servers running between calls, so a server that holds state (a browser, a login) keeps it. Without a chat the server runs for this one request.
	session: str = args.get("_session", "")
	key: tuple[str, str] = (session, server)
	command: list[str] = [str(executable), *options]
	with _lock:
		running: _Server | None = _live.pop(key, None)
		# Restart after an exit or when mcp.json now names another program.
		if running and (running.process.poll() is not None or running.command != command):
			running.close()
			running = None
	if running is None:
		running = _Server(command, config.parent, stop)
	try:
		reply: dict = running.call(method, params, stop)
	finally:
		with _lock:
			# Two calls at once each start a server; the later one to finish replaces the earlier.
			other: _Server | None = _live.pop(key, None)
			if other:
				other.close()
			if session and not running.closed and running.process.poll() is None:
				_live[key] = running
				# ponytail: eight servers at most across all chats, the longest idle one goes first; servers of a deleted chat stay until then or until exit.
				while len(_live) > 8:
					_live.pop(next(iter(_live))).close()
			else:
				running.close()
	if "error" in reply:
		raise ValueError(f"MCP error: {reply['error']}")

	return json.dumps(reply["result"], ensure_ascii=False)
