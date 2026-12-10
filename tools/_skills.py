"""Skills: how-to procedures the user or the model saved for reuse. Each is ~/.daedalus/skills/<name>/SKILL.md in the format plugin skills use: name and description between two --- lines, then the instructions. Other files may sit beside it."""
import re
import shutil
from pathlib import Path

ROOT: Path = Path.home() / ".daedalus" / "skills"
LIMIT: int = 40
BODY_LIMIT: int = 20000

def check(name: str) -> str:
	if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name):
		raise ValueError("A skill name is lowercase letters, digits and hyphens, up to 64 characters.")
	return name

def read(name: str) -> tuple[str, str]:
	"""The description and instructions of a saved skill."""
	file: Path = ROOT / check(name) / "SKILL.md"
	try:
		text: str = file.read_text(encoding="utf-8-sig")
	except OSError:
		raise ValueError(f"No skill is named {name}. Use skills_list to see the saved ones.") from None
	description: str = ""
	if text.startswith("---"):
		header, _rule, text = text[3:].partition("\n---")
		for line in header.splitlines():
			key, _colon, value = line.partition(":")
			if key.strip() == "description":
				description = value.strip().strip("\"'")
	return description, text.strip()

def catalog() -> list[tuple[str, str]]:
	"""Name and description of every saved skill, by name. Folders that are not skills are skipped."""
	found: list[tuple[str, str]] = []
	if ROOT.is_dir():
		for folder in sorted(ROOT.iterdir()):
			try:
				found.append((folder.name, read(folder.name)[0]))
			except ValueError:
				continue
	return found

def save(name: str, description: str, body: str, replace: bool) -> None:
	description = " ".join(description.split())
	body = body.strip()
	if not 1 <= len(description) <= 300:
		raise ValueError("Describe when to use the skill in one sentence, up to 300 characters.")
	if not 1 <= len(body) <= BODY_LIMIT:
		raise ValueError(f"Give the instructions, up to {BODY_LIMIT:,} characters.")
	folder: Path = ROOT / check(name)
	if folder.exists() and not replace:
		raise ValueError(f"A skill named {name} exists. Set replace to change it.")
	if not folder.exists() and len(catalog()) >= LIMIT:
		raise ValueError(f"There are already {LIMIT} skills. Delete one first.")
	folder.mkdir(parents=True, exist_ok=True)
	(folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n", encoding="utf-8")

def delete(name: str) -> None:
	read(name)
	shutil.rmtree(ROOT / name)

def note() -> str:
	"""The line added to every request so the model knows which skills exist. Empty without skills."""
	skills: list[tuple[str, str]] = catalog()
	if not skills:
		return ""
	return "\nSaved skills are procedures the user keeps for repeated jobs. When the request matches one, call skill_view with its name first and follow it:\n" + "\n".join(f"- {name}: {description[:200]}" for name, description in skills[:LIMIT])

if __name__ == "__main__":
	import tempfile

	ROOT = Path(tempfile.mkdtemp(), "skills")
	assert catalog() == [] and note() == ""
	save("release-build", "How to build a release", "1. Run the tests.\n2. Tag.", False)
	assert read("release-build") == ("How to build a release", "1. Run the tests.\n2. Tag.") and "- release-build: How to build" in note()
	for arguments in (("release-build", "x", "y", False), ("Bad Name", "x", "y", False), ("../up", "x", "y", False), ("ok", "", "y", False), ("ok", "x", "", False)):
		try:
			save(*arguments)
		except ValueError:
			continue
		raise AssertionError(arguments)
	save("release-build", "Changed", "New steps", True)
	# A skill written by hand, with quotes, extra keys and no blank line, and a stray folder beside it.
	(ROOT / "by-hand").mkdir()
	(ROOT / "by-hand" / "SKILL.md").write_text("---\nname: by-hand\ndescription: \"Typed in an editor\"\nlicense: MIT\n---\nDo the thing.", encoding="utf-8")
	(ROOT / "not a skill").mkdir()
	assert catalog() == [("by-hand", "Typed in an editor"), ("release-build", "Changed")] and read("by-hand")[1] == "Do the thing."
	delete("release-build")
	assert [name for name, description in catalog()] == ["by-hand"]
	try:
		delete("release-build")
		raise AssertionError("deleted twice")
	except ValueError:
		pass
	print("skills ok")
