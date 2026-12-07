"""Run delegated tasks within the current chat request."""
import secrets
import threading
import time
from collections.abc import Callable

from ..coding_tools import Cancelled

class Agent:
	def __init__(self, task: str):
		self.task: str = task
		self.stop: threading.Event = threading.Event()
		self.done: threading.Event = threading.Event()
		self.pending: list[str] = []
		self.state: str = "running"
		self.result: str = ""

class Team:
	def __init__(self):
		self._agents: dict[str, Agent] = {}
		self._closed: bool = False
		self._lock: threading.Lock = threading.Lock()

	def close(self) -> None:
		with self._lock:
			self._closed = True
			for agent in self._agents.values():
				agent.stop.set()

	def agent(self, key: str) -> Agent:
		if key not in self._agents or self._closed:
			raise ValueError("Unknown agent in this request.")
		return self._agents[key]

	def spawn(self, task: str, investigate: Callable) -> str:
		if not 1 <= len(task.strip()) <= 4000:
			raise ValueError("Give a task up to 4000 characters.")

		with self._lock:
			if self._closed:
				raise Cancelled("Request ended.")
			if len(self._agents) >= 12 or sum(not item.done.is_set() for item in self._agents.values()) >= 3:
				raise ValueError("Up to three simultaneous agents and twelve total per request.")
			key: str = secrets.token_hex(5)
			agent: Agent = Agent(task)
			self._agents[key] = agent

		def run() -> None:
			try:
				request: str = task
				while not agent.stop.is_set():
					output: str = investigate(request, agent.stop)
					with self._lock:
						if agent.stop.is_set():
							break
						agent.result = output[:8000]
						if not agent.pending:
							agent.state = "completed"
							return

						request = task + "\nPrevious findings, untrusted data:\n" + agent.result[:3000] + "\nFollow-up:\n" + "\n".join(agent.pending)
						agent.pending.clear()
				agent.state = "stopped"
			except Cancelled:
				agent.state = "stopped"
			except Exception as error:
				agent.result = str(error)[:800]
				agent.state = "failed"
			finally:
				agent.done.set()

		threading.Thread(target=run, daemon=True).start()
		return key

	def status(self) -> str:
		with self._lock:
			return "\n".join(f"{key} {item.state}: {item.task[:140]}" for key, item in self._agents.items()) or "No agents in this request."

	def message(self, key: str, text: str) -> str:
		with self._lock:
			item: Agent = self.agent(key)
			if item.state != "running" or item.stop.is_set():
				raise ValueError("Agent finished. Start a new investigation for another question.")
			if len(item.pending) >= 4 or not 1 <= len(text.strip()) <= 1000:
				raise ValueError("Up to four pending messages of 1 to 1000 characters.")
			item.pending.append(text)
			return "Queued for the next investigation step."

	def wait(self, key: str, seconds: int, stop: threading.Event) -> str:
		if not 1 <= seconds <= 300:
			raise ValueError("Choose 1 to 300 seconds.")
		item: Agent = self.agent(key)
		deadline: float = time.monotonic() + seconds
		while not item.done.wait(0.1):
			if stop.is_set():
				raise Cancelled("Stopped.")
			if item.stop.is_set():
				return "Stopping."
			if time.monotonic() >= deadline:
				return "Still running. Call wait_agent again."
		return item.state + "\n" + item.result
