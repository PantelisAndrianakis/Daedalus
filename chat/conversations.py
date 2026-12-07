"""Read saved chats and maintain project membership and memory."""
import hashlib
import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from tools import _logs

from chat.usage import legacyUsage
from chat.memory import FACT_PREFIX, MEMORY_LOCK, PRIVATE_RE, projectNotes, storedFacts
from core.config import CONV_DIR, PROJECTS_PATH, validComponent, writeJson

def nowIso() -> str:
	return datetime.now().isoformat(timespec="seconds")

def loadConversations(projects: dict[str, list[str]], notes: dict[str, str], preferences: dict[str, str]) -> list[dict]:
	"""Validate the entire archive before moving any legacy files. Folder membership wins on restart."""
	root: Path = Path(CONV_DIR)
	oldRoot: Path = root.with_name("conversations")
	if root.name == "projects" and oldRoot.exists():
		if root.exists():
			raise FileExistsError(f"Both {root} and {oldRoot} exist. Keep one active project folder to avoid overwriting chats.")
		if not oldRoot.is_dir() or oldRoot.resolve() != oldRoot.absolute():
			raise ValueError(f"Invalid conversation folder: {oldRoot}")
		oldRoot.rename(root)
	root.mkdir(exist_ok=True, parents=True)
	index: Path = Path(PROJECTS_PATH)
	legacy: dict = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}
	if not isinstance(legacy, dict):
		raise ValueError("Invalid projects.json")

	ungrouped: list[str] = []
	owners: dict[str, str] = {}
	names: dict[str, str] = {"ungrouped": "Ungrouped"}
	for name, members in legacy.items():
		if not validComponent(name) or name.casefold() in names or name.casefold() == "memory.json" or not isinstance(members, list):
			raise ValueError(f"Invalid project in projects.json: {name}")

		names[name.casefold()] = name
		for member in members:
			if not isinstance(member, str) or member in owners:
				raise ValueError("Invalid or duplicate project membership.")
			owners[member] = name

	conversations: list[dict] = []
	seen: set[str] = set()
	moves: list[tuple[Path, Path]] = []
	folders: list[Path] = [root]
	for entry in root.iterdir():
		if entry.is_symlink() or entry.resolve().parent != root.resolve():
			raise ValueError(f"Linked conversation path: {entry}")

		if entry.is_dir():
			key: str = entry.name.casefold()
			if not validComponent(entry.name) or key == "memory.json" or names.get(key, entry.name) != entry.name:
				raise ValueError(f"Conflicting project folder: {entry}")

			names[key] = entry.name
			folders.append(entry)

	for folder in folders:
		for path in folder.iterdir():
			if path.is_symlink() or path.resolve().parent != folder.resolve():
				raise ValueError(f"Linked conversation file: {path}")

			if not path.is_file() or path.suffix.lower() != ".json":
				continue

			data: dict = json.loads(path.read_text(encoding="utf-8"))
			if not isinstance(data, dict):
				raise ValueError(f"Invalid JSON object in {path}")

			if path.name.casefold() == "memory.json":
				if "messages" in data or path.name != "memory.json":
					raise ValueError(f"Reserved memory filename: {path}")
				continue

			chatId: str = data.get("id", "")
			if not validComponent(chatId) or path.name != chatId + ".json" or chatId.casefold() in seen or not isinstance(data.get("messages"), list) or not isinstance(data.get("updated"), str) or not isinstance(data.get("title"), str):
				raise ValueError(f"Invalid or duplicate conversation: {path}")

			seen.add(chatId.casefold())
			name = folder.name
			if folder == root:
				name = owners.get(chatId, "Ungrouped")
				moves.append((path, root / name / path.name))

			if name != "Ungrouped":
				projects.setdefault(name, []).append(chatId)
			else:
				ungrouped.append(chatId)
			if not isinstance(data.get("usage"), dict):
				data["usage"] = legacyUsage(data["messages"])
			conversations.append(data)

	for name in names.values():
		if name != "Ungrouped":
			projects.setdefault(name, [])

	globalFile: Path = root / "memory.json"
	if globalFile.exists():
		preferences.update(json.loads(globalFile.read_text(encoding="utf-8")))
		if not all(isinstance(value, str) for value in preferences.values()):
			raise ValueError("Invalid general memory.")

	memories: dict[str, dict] = {}
	for name in names.values():
		path = root / name / "memory.json"
		memory: dict = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
		if not isinstance(memory, dict) or not all(isinstance(value, str) for value in memory.values()):
			raise ValueError(f"Invalid project memory: {path}")

		memories[name] = memory
		for chatId in projects.get(name, ungrouped):
			if chatId in memory:
				notes[chatId] = memory[chatId]

	for chat in conversations:
		chatId = chat["id"]
		if chatId not in notes:
			notes[chatId] = chat.get("projectNote") or projectNotes(chat)

	if moves or index.exists():
		backup: Path = Path(tempfile.mkdtemp(prefix="migration-", dir=root.parent))
		sources: list[Path] = [source for source, destination in moves]
		(backup / root.name).mkdir()
		if index.exists():
			sources.append(index)

		for source in sources:
			copy: Path = backup / source.name if source == index else backup / root.name / source.name
			if copy.exists():
				raise ValueError(f"Conflicting backup name: {copy}")

			shutil.copy2(source, copy)
			if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(copy.read_bytes()).digest():
				raise OSError(f"Backup verification failed: {source}")

	for name in names.values():
		(root / name).mkdir(exist_ok=True)

	for source, destination in moves:
		if destination.exists():
			raise FileExistsError(destination)
		source.rename(destination)

	for name, memory in memories.items():
		path = root / name / "memory.json"
		expected: dict = {}
		for chatId in projects.get(name, ungrouped):
			expected[chatId] = notes[chatId]
		# Remembered facts are not chat notes; keep them when the file is normalized.
		for key, value in memory.items():
			if key.startswith(FACT_PREFIX):
				expected[key] = value

		if not path.exists() or memory != expected:
			writeJson(path, expected)

	if not globalFile.exists():
		writeJson(globalFile, preferences)

	if index.exists():
		index.rename(backup / "original-projects.json")

	return sorted(conversations, key=lambda c: c["updated"], reverse=True)

def chatTitle(text: str) -> str:
	text = " ".join(text.split())
	if not text:
		return "Image review"
	text = re.sub(r"(?i)^(?:(?:please|can you|could you|would you|i want you to|help me|i need you to|/plugin)\s+)+", "", text)
	text = re.sub(r"(?i)https?://github\.com/[\w.-]+/([\w.-]+)\S*", lambda match: match[1].rstrip(".").removesuffix(".git"), text)
	text = re.sub(r"(?i)https?://([^/?#\s]+)\S*", r"\1", text)
	text = re.sub(r"(?i)(?:[a-z]:[\\/]|/)(?:[^/\\\s]+[/\\])+([^/\\\s]+)", r"\1", text)
	text = re.split(r"[!?;]|\.\s|,\s+(?:and|then)\b", text, maxsplit=1)[0].strip(" .#/-")
	if not text or PRIVATE_RE.search(text):
		return "Chat request"
	words: list[str] = text.split()[:6]
	while len(words) > 1 and (len(" ".join(words)) > 30 or words[-1].lower() in ("the", "a", "an", "and", "to", "for", "in", "with", "of", "on")):
		words.pop()
	title: str = " ".join(words)
	return title[:1].upper() + title[1:30]

class ConversationStore:
	def chatPath(self, chatId: str) -> Path:
		for name, members in self.projects.items():
			if chatId in members:
				return Path(CONV_DIR, name, chatId + ".json")
		return Path(CONV_DIR, "Ungrouped", chatId + ".json")

	def saveMemory(self, name: str) -> None:
		name = name or "Ungrouped"
		members: list[str]
		if name == "Ungrouped":
			members = []
			for path in Path(CONV_DIR, name).glob("*.json"):
				if path.name != "memory.json":
					members.append(path.stem)
		else:
			members = self.projects[name]

		memory: dict[str, str] = {}
		for chatId in members:
			memory[chatId] = self.notes.get(chatId, "")

		path: Path = Path(CONV_DIR, name, "memory.json")
		try:
			# Notes are rebuilt from chats; remembered facts exist only on disk, so carry them over.
			with MEMORY_LOCK:
				memory.update(storedFacts(path))
				writeJson(path, memory)
		except (OSError, ValueError) as error:
			_logs.failure("daedalus", "Project memory save failed", error)
			self.write(f"Cannot save project memory: {error}")

	def saveConversation(self, conversation: dict) -> None:
		path: Path = self.chatPath(conversation["id"])
		writeJson(path, conversation)
		self.saveMemory(path.parent.name)

	def findConversation(self, conversationId: str) -> dict | None:
		if self.current is not None and self.current["id"] == conversationId:
			return self.current
		for conversation in self.conversations:
			if conversation["id"] == conversationId:
				return conversation
		return None
