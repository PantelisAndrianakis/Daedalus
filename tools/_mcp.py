import asyncio
import json
import os
import subprocess
import threading
from asyncio.subprocess import DEVNULL, PIPE, Process
from pathlib import Path

from .coding_tools import Cancelled

async def _exchange(process: Process, number: int, method: str, params: dict) -> dict:
	message: dict = {"jsonrpc": "2.0", "method": method, "params": params}
	if number:
		message["id"] = number

	process.stdin.write(json.dumps(message).encode() + b"\n")
	await process.stdin.drain()
	if not number:
		return {}

	while True:
		line: bytes = await process.stdout.readline()
		if not line:
			raise ValueError("MCP server closed without a response.")

		reply: dict = json.loads(line)
		if "method" in reply:
			await asyncio.sleep(0)
			if "id" in reply:
				answer: dict = {"jsonrpc": "2.0", "id": reply["id"]}
				if reply["method"] == "ping":
					answer["result"] = {}
				else:
					answer["error"] = {"code": -32601, "message": "Unsupported method"}

				process.stdin.write(json.dumps(answer).encode() + b"\n")
				await process.stdin.drain()

			continue

		if reply.get("jsonrpc") != "2.0" or reply.get("id") != number:
			raise ValueError("Unexpected MCP response.")

		if "error" in reply:
			raise ValueError(f"MCP error: {str(reply['error'])[:1000]}")

		return reply["result"]

async def _session(command: list[str], directory: Path, method: str, params: dict, stop: threading.Event) -> dict:
	environment: dict[str, str] = {}
	for key in ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"):
		if key in os.environ:
			environment[key] = os.environ[key]

	process: Process = await asyncio.create_subprocess_exec(*command, cwd=directory, env=environment, stdin=PIPE, stdout=PIPE, stderr=DEVNULL, limit=1048576, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
	try:
		versions: tuple[str, ...] = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
		hello: dict = await _exchange(process, 1, "initialize", {"protocolVersion": versions[0], "capabilities": {}, "clientInfo": {"name": "Daedalus", "version": "1"}})
		if hello.get("protocolVersion") not in versions:
			raise ValueError("Unsupported MCP version.")

		await _exchange(process, 0, "notifications/initialized", {})
		if stop.is_set():
			raise Cancelled("Stopped.")

		return await _exchange(process, 2, method, params)
	finally:
		process.stdin.close()
		if process.returncode is None:
			try:
				process.kill()
			except ProcessLookupError:
				pass

		await asyncio.wait_for(process.wait(), 2)

async def _run(command: list[str], directory: Path, method: str, params: dict, stop: threading.Event) -> dict:
	task: asyncio.Task = asyncio.create_task(_session(command, directory, method, params, stop))
	deadline: float = asyncio.get_running_loop().time() + 30
	while not task.done():
		await asyncio.wait([task], timeout=0.1)
		if stop.is_set() or asyncio.get_running_loop().time() >= deadline:
			task.cancel()
			await asyncio.gather(task, return_exceptions=True)
			if stop.is_set():
				raise Cancelled("Stopped.")

			raise TimeoutError("MCP server timed out.")

	return task.result()

def request(args: dict, stop: threading.Event) -> str:
	config: Path = Path.home() / ".daedalus" / "mcp.json"
	resolved: Path = config.resolve()
	if resolved != config or resolved.is_relative_to(Path.cwd().resolve()) or resolved.is_relative_to(Path(__file__).resolve().parents[1]):
		raise ValueError("Use a trusted MCP configuration outside the workspace without links.")

	if not config.is_file():
		return f"No MCP servers configured. Configure {config}."

	servers: dict = json.loads(config.read_text(encoding="utf-8-sig"))["mcpServers"]
	if "server" not in args:
		return json.dumps(list(servers))[:12000]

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

	result: dict = asyncio.run(_run([str(executable), *options], config.parent, method, params, stop))
	output: str = json.dumps(result, ensure_ascii=False)
	if len(output) > 12000:
		return output[:12000] + "\n[MCP response truncated]"

	return output
