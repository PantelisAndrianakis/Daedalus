"""Build provider commands and parse command-line responses."""
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from tools import _desktop, _logs, coding_tools

from core.config import CLI_PREAMBLE, CLI_SHAPES, IS_WINDOWS, NO_WINDOW
from ui import lang

def cliModels(config: dict[str, str]) -> list[str]:
	"""Chat model names (tool or tool:model) from the Cloud models settings, for installed tools only."""
	names: list[str] = []
	for tool in CLI_SHAPES:
		if shutil.which(tool):
			for entry in config.get(tool, "default").split(","):
				model: str = entry.strip()
				if model:
					names.append(tool if model == "default" else f"{tool}:{model}")
	return names

def openConsole(command: list[str]) -> None:
	"""Run an interactive command (install, sign in) in a terminal window the user can type into."""
	if IS_WINDOWS:
		subprocess.Popen(["cmd", "/k"] + command, creationflags=subprocess.CREATE_NEW_CONSOLE)
		return
	# ponytail: common Linux terminals only; add yours here if none of these is installed
	for terminal in (["x-terminal-emulator", "-e"], ["gnome-terminal", "--"], ["konsole", "-e"], ["xterm", "-e"]):
		if shutil.which(terminal[0]):
			subprocess.Popen(terminal + command)
			return
	raise OSError("no terminal program found; run this yourself: " + " ".join(command))

def cliCommand(name: str, folder: str, autonomous: bool = False) -> list[str]:
	tool: str = name.split(":")[0]
	shape: dict[str, list[str]] = CLI_SHAPES[tool]
	model: list[str] = []
	if ":" in name:
		identifier: str = name.split(":", 1)[1]
		if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/@+-]*", identifier):
			raise ValueError("Invalid model name.")
		model = shape["model"] + [identifier]

	command: list[str] = [shutil.which(tool) or tool] + shape["before"] + model + shape["after"]
	if tool == "codex" and (not autonomous or not model):
		# Use the account default rather than inheriting a desktop-only model from the CLI configuration.
		command.insert(-1, "--ignore-user-config")

	if autonomous:
		return command

	if tool == "claude":
		command.extend(["--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", ""])
	elif tool == "codex":
		command[-1:-1] = ["--sandbox", "read-only", "-c", 'web_search="disabled"']
		for feature in ("shell_tool", "unified_exec", "apps", "multi_agent", "hooks", "plugins", "browser_use", "computer_use", "view_image", "image_generation", "skill_search", "in_app_browser"):
			command[1:1] = ["--disable", feature]
	elif tool == "gemini":
		# This policy travels with the isolated invocation and never changes the user's settings.
		policy: Path = Path(folder, "deny.toml")
		command.extend(["--extensions", "none", "--allowed-mcp-server-names", "daedalus-no-servers", "--admin-policy", str(policy)])
		policy.write_text('[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 999\n', encoding="utf-8")
	return command

def cliPrompt(messages: list[dict], ticket: str, steps: list[dict], autonomous: bool, active: set[str] | None = None, desktop: _desktop.Grant | None = None) -> str:
	"""Frame the transcript as data. Only a complete response with this round's ticket can request a tool."""
	transcript: list[dict] = []
	for message in messages:
		content: object = message["content"]
		if not isinstance(content, str):
			content = " ".join(part.get("text", "") for part in content)
		transcript.append({"role": message["role"], "content": content})

	example: dict = {"daedalus": ticket, "tool": "TOOL_NAME", "arguments": {"path": "ABSOLUTE_PATH"}}
	routing: str = "Use your own native tools first when permitted. Answer in plain text after native execution. The following JSON protocol is a fallback only for missing capabilities. Do not repeat completed actions or retry a denial through another tool." if autonomous else "Do not use native tools. Request computer access through Daedalus so the user can review each action."
	if active is None:
		active = coding_tools.CORE
	if "tool_search" in active:
		routing += " " + coding_tools.catalog(desktop) + _desktop.policy(desktop)
	if not active:
		routing += " No further tool calls. Return your findings."

	offered: set[str] = coding_tools.offered(active, desktop)
	schemas: dict = {tool["function"]["name"]: tool["function"] for tool in coding_tools.TOOLS if tool["function"]["name"] in offered}
	parts: list[str] = [CLI_PREAMBLE, routing, "For a tool request only, return exactly one JSON object with this ticket, no fences or other text. Replace placeholders and supply the required arguments. Escape Windows backslashes in JSON.", json.dumps(example), "Tools and arguments:", json.dumps(schemas), "Chat history:", json.dumps(transcript, ensure_ascii=False), "Completed actions for this request, oldest first:", json.dumps(steps, ensure_ascii=False)]
	return "\n".join(parts)

def cliAnswer(out: str) -> str:
	"""The reply out of a tool's output: claude and gemini print one JSON object, codex prints one JSON event per line."""
	try:
		whole: object = json.loads(out)
		if isinstance(whole, dict):
			if whole.get("is_error") or whole.get("error"):
				raise ValueError(cliError(out, ""))
			for key in ("result", "response", "text"):
				if isinstance(whole.get(key), str) and whole[key].strip():
					return whole[key]
	except json.JSONDecodeError:
		pass
	found: list[str] = []
	for line in out.splitlines():
		try:
			event: object = json.loads(line)
		except json.JSONDecodeError:
			continue
		item: object = event.get("item") if isinstance(event, dict) else None
		if isinstance(item, dict) and event.get("type") == "item.completed" and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
			found.append(item["text"])
	if not found:
		raise ValueError("The provider returned no assistant message.")
	return found[-1]

def cliError(out: str, err: str) -> str:
	"""The human part of a tool's failure: claude's result, gemini's error.message or codex's last error event."""
	found: str = ""
	for line in [out, err] + out.splitlines():
		try:
			event: object = json.loads(line)
		except json.JSONDecodeError:
			continue
		if not isinstance(event, dict):
			continue
		failure: object = event.get("error")
		if isinstance(event.get("result"), str) and event.get("is_error"):
			found = event["result"]
		elif isinstance(failure, dict) and isinstance(failure.get("message"), str):
			found = failure["message"]
		elif event.get("type") == "error" and isinstance(event.get("message"), str):
			found = event["message"]
	# Codex wraps the API's JSON error inside its own message.
	try:
		found = json.loads(found)["error"]["message"]
	except (json.JSONDecodeError, KeyError, TypeError):
		pass
	return (found or err.strip() or out.strip())[:400]

def endTree(proc: subprocess.Popen) -> None:
	"""Kill a tool and the helpers it started, or their open pipes keep the wait going."""
	if IS_WINDOWS:
		subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
	else:
		proc.kill()

class ProviderControls:
	def cliAction(self, command: list[str]) -> None:
		"""Install or Sign in: a terminal window, since both ask the user things. Test afterwards."""
		try:
			openConsole(command)
			self.write("Opened a terminal for: " + " ".join(command) + ". Finish there, then press Test.")
		except OSError as e:
			_logs.failure("daedalus", "Provider terminal failed", e)
			self.write(f"ERROR: {e}")

	def cliTest(self, tool: str) -> None:
		"""Ask the first model listed for the tool to reply OK, and show what happened next to it."""
		self.saveFromUi()
		names: list[str] = [name for name in cliModels(self.settings["cli_models"]) if name.split(":")[0] == tool]
		if not names:
			self.cliStatus[tool].config(text=lang.tr("not installed: press Install" if not shutil.which(tool) else "no models listed"))
			return
		self.cliStatus[tool].config(text=f"testing {names[0]}...")

		def worker() -> None:
			started: float = time.time()
			try:
				with tempfile.TemporaryDirectory(prefix="daedalus-test-") as folder:
					result: subprocess.CompletedProcess = subprocess.run(cliCommand(names[0], folder), input=b"Reply only OK.", capture_output=True, cwd=folder, timeout=300, creationflags=NO_WINDOW)
				out: str = result.stdout.decode("utf-8", "replace")
				text: str = f"{names[0]} works ({time.time() - started:.0f} s)" if result.returncode == 0 else f"{names[0]}: {cliError(out, result.stderr.decode('utf-8', 'replace'))}"
			except (OSError, ValueError, subprocess.TimeoutExpired) as e:
				text = f"{names[0]}: {e}"
			self.events.put(("cli_status", (tool, lang.tr("Not signed in: press Sign in") if "auth" in text.lower() else text[:200])))
			self.events.put(("log", f"Test {tool}: {text}"))

		threading.Thread(target=worker, daemon=True).start()
