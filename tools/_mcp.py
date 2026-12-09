import atexit
import json
import os
import queue
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

from .coding_tools import Cancelled

VERSIONS: tuple[str, ...] = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# Servers left running, most recently used last: (chat session, server name) to its process.
_live: dict[tuple[str, str], "_Server | _Remote"] = {}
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

	def alive(self) -> bool:
		return not self.closed and self.process.poll() is None

	def close(self) -> None:
		self.closed = True
		if self.process.poll() is None:
			try:
				self.process.kill()
			except OSError:
				pass

class _NoRedirect(urllib.request.HTTPRedirectHandler):
	"""A redirect would carry the configured secret headers to a host the user never named."""

	def redirect_request(self, *unused: object) -> None:
		return None

class _Remote:
	"""One remote MCP server, reached over the Streamable HTTP transport: each request is a POST that answers with JSON or an event stream."""

	def __init__(self, command: list[str], directory: Path, stop: threading.Event):
		# The address and the headers as JSON, in the shape a local server keeps its command line, so a changed entry is noticed the same way.
		self.command: list[str] = command
		self.number: int = 0
		self.closed: bool = False
		self.busy: threading.Lock = threading.Lock()
		# Set by the server's replies: its session and the protocol version it agreed to.
		self.headers: dict[str, str] = {}
		self.opener: urllib.request.OpenerDirector = urllib.request.build_opener(_NoRedirect)
		hello: dict = self.call("initialize", {"protocolVersion": VERSIONS[0], "capabilities": {}, "clientInfo": {"name": "Daedalus", "version": "1"}}, stop)
		if hello.get("protocolVersion") not in VERSIONS:
			self.close()
			raise ValueError("Unsupported MCP version.")
		self.headers["MCP-Protocol-Version"] = hello["protocolVersion"]
		self.post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}, 0)

	def post(self, message: dict, number: int) -> dict:
		"""Send one message and return the reply carrying this number, or {} for a notification."""
		headers: dict[str, str] = json.loads(self.command[1]) | {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"} | self.headers
		try:
			with self.opener.open(urllib.request.Request(self.command[0], json.dumps(message).encode(), headers), timeout=30) as response:
				if response.headers.get("Mcp-Session-Id"):
					self.headers["Mcp-Session-Id"] = response.headers["Mcp-Session-Id"]
				if not number:
					return {}
				if response.headers.get_content_type() != "text/event-stream":
					# ponytail: replies over 32 MB are cut and fail to parse; no tool reply should be that large.
					return json.loads(response.read(32 << 20))
				# An event stream: each event's data lines hold one message, a blank line ends it. Server requests on the stream go unanswered.
				data: list[bytes] = []
				for line in response:
					if line.startswith(b"data:"):
						data.append(line[5:].strip())
					elif not line.strip() and data:
						reply: dict = json.loads(b"\n".join(data))
						data = []
						if reply.get("id") == number and "method" not in reply:
							return reply
				raise ValueError("MCP server closed without a response.")
		except urllib.error.HTTPError as error:
			raise ValueError(f"MCP server answered HTTP {error.code}.") from error
		except OSError as error:
			raise ValueError("MCP server unreachable.") from error

	def call(self, method: str, params: dict, stop: threading.Event) -> dict:
		"""Same contract as a local server's call. The request runs in its own thread so Stop is not held up by the network."""
		with self.busy:
			self.number += 1
			done: queue.Queue = queue.Queue()

			def work(number: int) -> None:
				try:
					done.put(self.post({"jsonrpc": "2.0", "id": number, "method": method, "params": params}, number))
				except Exception as error:
					done.put(error)

			threading.Thread(target=work, args=(self.number,), daemon=True).start()
			deadline: float = time.monotonic() + 30
			try:
				while True:
					if stop.is_set():
						raise Cancelled("Stopped.")
					if time.monotonic() >= deadline:
						raise TimeoutError("MCP server timed out.")
					try:
						reply: dict | Exception = done.get(timeout=0.1)
					except queue.Empty:
						continue
					if isinstance(reply, Exception):
						raise reply
					if reply.get("jsonrpc") != "2.0" or reply.get("id") != self.number:
						raise ValueError("Unexpected MCP response.")
					if "error" in reply:
						return {"error": reply["error"]}
					return {"result": reply["result"]} if method != "initialize" else reply["result"]
			except BaseException:
				self.close()
				raise

	def alive(self) -> bool:
		return not self.closed

	def close(self) -> None:
		"""Tell the server the session is over, without waiting on it."""
		if self.closed:
			return
		self.closed = True
		if "Mcp-Session-Id" in self.headers:
			request: urllib.request.Request = urllib.request.Request(self.command[0], headers=json.loads(self.command[1]) | self.headers, method="DELETE")
			threading.Thread(target=lambda: _quiet(self.opener, request), daemon=True).start()

def _quiet(opener: urllib.request.OpenerDirector, request: urllib.request.Request) -> None:
	try:
		opener.open(request, timeout=5).close()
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
	command: list[str] = []
	if "url" in entry:
		address: str = entry["url"]
		secrets: dict = entry.get("headers", {})
		parts: SplitResult | None = urlsplit(address) if isinstance(address, str) else None
		# Plain http would send the headers, usually an access token, readable to anyone on the way; this machine itself is the one exception.
		if not parts or not parts.hostname or parts.scheme not in ("https", "http") or (parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1", "::1")):
			raise ValueError("Configure an https URL. Plain http is accepted for localhost only.")
		if not isinstance(secrets, dict) or not all(isinstance(key, str) and isinstance(value, str) for key, value in secrets.items()):
			raise ValueError("Configure headers as an object of text values.")
		command = [address, json.dumps(secrets, sort_keys=True)]
	else:
		executable: Path = Path(entry["command"])
		options: list[str] = entry.get("args", [])
		if not executable.is_absolute() or not executable.is_file() or not isinstance(options, list) or not all(isinstance(option, str) for option in options):
			raise ValueError("Configure an absolute executable path and a list of string arguments.")
		command = [str(executable), *options]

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
	with _lock:
		running: _Server | _Remote | None = _live.pop(key, None)
		# Restart after an exit or when mcp.json now names another program or address.
		if running and (not running.alive() or running.command != command):
			running.close()
			running = None
	if running is None:
		running = (_Remote if "url" in entry else _Server)(command, config.parent, stop)
	try:
		reply: dict = running.call(method, params, stop)
	finally:
		with _lock:
			# Two calls at once each start a server; the later one to finish replaces the earlier.
			other: _Server | _Remote | None = _live.pop(key, None)
			if other:
				other.close()
			if session and running.alive():
				_live[key] = running
				# ponytail: eight servers at most across all chats, the longest idle one goes first; servers of a deleted chat stay until then or until exit.
				while len(_live) > 8:
					_live.pop(next(iter(_live))).close()
			else:
				running.close()
	if "error" in reply:
		raise ValueError(f"MCP error: {reply['error']}")

	return json.dumps(reply["result"], ensure_ascii=False)
