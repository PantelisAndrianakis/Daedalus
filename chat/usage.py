"""Recorded model usage for chat requests and saved conversations."""
import json
import re
import threading
from collections import Counter

def legacyUsage(messages: list[dict]) -> dict:
	totals: Counter = Counter()
	for message in messages:
		if not isinstance(message, dict) or message.get("role") != "assistant":
			continue
		totals["partial"] += 1
		totals["runs"] += 1
		stats: str = str(message.get("stats", ""))
		match = re.search(r", (\d+(?:\.\d+)?) s$", stats)
		if match and not stats.startswith("error:"):
			totals["seconds"] += float(match[1])
			totals["timed"] += 1
		count = re.fullmatch(r"[\d.]+ tok/s, (\d+) tokens, [\d.]+ s", stats)
		if count:
			totals["output"] += int(count[1])
	return dict(totals)

class Usage:
	def __init__(self):
		self._counts: Counter = Counter()
		self._lock = threading.Lock()

	def totals(self) -> dict:
		with self._lock:
			return dict(self._counts)

	def record(self, response: dict) -> None:
		usage: dict = response.get("usage") or {}
		timing: dict = response.get("timings") or {}
		if not isinstance(usage, dict) or not isinstance(timing, dict):
			usage = {}
			timing = {}
		prompt = usage.get("prompt_tokens", usage.get("input_tokens", timing.get("prompt_n")))
		output = usage.get("completion_tokens", usage.get("output_tokens", timing.get("predicted_n")))
		with self._lock:
			if type(prompt) is int and prompt >= 0:
				self._counts["input"] += prompt
				for key in ("cache_creation_input_tokens", "cache_read_input_tokens"):
					value = usage.get(key)
					if type(value) is int and value > 0:
						self._counts["input"] += value
			if type(output) is int and output >= 0:
				self._counts["output"] += output
			if type(prompt) is not int or type(output) is not int or prompt < 0 or output < 0:
				self._counts["partial"] += 1

	def cli(self, text: str) -> None:
		try:
			events: list = [json.loads(text)]
		except ValueError:
			events = []
			for line in text.splitlines():
				try:
					events.append(json.loads(line))
				except ValueError:
					continue
		found: bool = False
		for event in events:
			if not isinstance(event, dict):
				continue
			if event.get("usage"):
				self.record(event)
				found = True
				continue
			stats = event.get("stats")
			if not isinstance(stats, dict) or not isinstance(stats.get("models"), dict):
				continue
			for model in stats["models"].values():
				if not isinstance(model, dict) or not isinstance(model.get("tokens"), dict):
					continue
				tokens: dict = model["tokens"]
				prompt = tokens.get("prompt")
				total = tokens.get("total")
				output = total - prompt if type(total) is int and type(prompt) is int else tokens.get("candidates")
				self.record({"usage": {"input_tokens": prompt, "output_tokens": output}})
				found = True
		if not found:
			self.record({})
