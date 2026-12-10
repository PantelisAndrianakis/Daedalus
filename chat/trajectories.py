"""Chats as training data, one JSON object per line in the chat-completions shape fine-tuning tools read: a "messages" list, plus the "tools" that were offered. record() keeps whole local runs as they finish, tool calls and results included; export() writes saved chats, which hold only what was said."""
import json
from datetime import datetime
from pathlib import Path

from core.config import CONV_DIR

FOLDER: Path = Path(CONV_DIR, "trajectories")

def clean(messages: list[dict]) -> list[dict]:
	"""The messages without attached pictures, which would put megabytes of base64 on every line."""
	result: list[dict] = []
	for message in messages:
		content: object = message.get("content")
		if isinstance(content, list):
			message = dict(message, content=[part if part.get("type") == "text" else {"type": "text", "text": "[image]"} for part in content])
		result.append(message)
	return result

def record(chat: str, model: str, messages: list[dict], tools: list[dict], answer: str, reasoning: str) -> Path:
	"""Append one finished run to this month's file: every message the model saw, the tool calls it made, their results and its final answer."""
	final: dict = {"role": "assistant", "content": answer}
	if reasoning:
		final["reasoning_content"] = reasoning
	FOLDER.mkdir(parents=True, exist_ok=True)
	file: Path = FOLDER / (datetime.now().strftime("%Y-%m") + ".jsonl")
	with open(file, "a", encoding="utf-8") as target:
		target.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"), "chat": chat, "model": model, "tools": tools, "messages": clean(messages) + [final]}, ensure_ascii=False) + "\n")
	return file

def export(conversations: list[dict], file: Path) -> int:
	"""Write each chat that has a reply as one line of user and assistant turns, and return how many were written. Replies that failed or were stopped are left out with the request before them."""
	written: int = 0
	with open(file, "w", encoding="utf-8") as target:
		for conversation in conversations:
			turns: list[dict] = []
			for message in conversation["messages"]:
				text: object = message.get("content")
				if message["role"] == "user":
					turns.append({"role": "user", "content": text if isinstance(text, str) else ""})
				elif turns and turns[-1]["role"] == "user":
					stats: str = message.get("stats", "")
					if not text or stats == "stopped" or stats.startswith("error"):
						turns.pop()
						continue
					turn: dict = {"role": "assistant", "content": text}
					if message.get("reasoning"):
						turn["reasoning_content"] = message["reasoning"]
					turns.append(turn)
			# A request still waiting for its reply teaches nothing.
			if turns and turns[-1]["role"] == "user":
				turns.pop()
			if turns:
				target.write(json.dumps({"chat": conversation["id"], "title": conversation["title"], "messages": turns}, ensure_ascii=False) + "\n")
				written += 1
	return written

if __name__ == "__main__":
	import tempfile

	FOLDER = Path(tempfile.mkdtemp(), "trajectories")
	run: list[dict] = [{"role": "system", "content": "You can use tools."}, {"role": "user", "content": [{"type": "text", "text": "What is in this?"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 5000}}]}, {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\": \"C:/a.txt\"}"}}]}, {"role": "tool", "tool_call_id": "1", "content": "hello"}]
	saved: Path = record("c1", "local", run, [{"type": "function", "function": {"name": "read_file"}}], "It says hello.", "Read it first.")
	record("c2", "local", run[:2], [], "Γεια", "")
	lines: list[dict] = [json.loads(line) for line in saved.read_text(encoding="utf-8").splitlines()]
	assert len(lines) == 2 and [message["role"] for message in lines[0]["messages"]] == ["system", "user", "assistant", "tool", "assistant"]
	assert lines[0]["messages"][-1] == {"role": "assistant", "content": "It says hello.", "reasoning_content": "Read it first."} and lines[0]["messages"][2]["tool_calls"][0]["function"]["name"] == "read_file"
	assert lines[0]["messages"][1]["content"][1] == {"type": "text", "text": "[image]"} and len(saved.read_text(encoding="utf-8")) < 2000 and lines[1]["messages"][-1]["content"] == "Γεια"
	# The run handed in keeps its picture: clean copies.
	assert run[1]["content"][1]["type"] == "image_url"
	chats: list[dict] = [
		{"id": "a", "title": "Good", "messages": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello", "reasoning": "greet", "stats": "5 tok/s"}, {"role": "user", "content": "Broken"}, {"role": "assistant", "content": "half", "stats": "stopped"}, {"role": "user", "content": "Again"}, {"role": "assistant", "content": "Done", "reasoning": "", "stats": "x"}]},
		{"id": "b", "title": "Only failures", "messages": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "", "stats": "error: boom"}]},
		{"id": "c", "title": "Unanswered", "messages": [{"role": "user", "content": "Hi"}]},
	]
	out: Path = FOLDER / "export.jsonl"
	assert export(chats, out) == 1
	only: dict = json.loads(out.read_text(encoding="utf-8"))
	assert only["messages"] == [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello", "reasoning_content": "greet"}, {"role": "user", "content": "Again"}, {"role": "assistant", "content": "Done"}]
	print("trajectories ok")
