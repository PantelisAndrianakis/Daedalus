from pathlib import Path

def detect(path: Path) -> str:
	if not path.is_dir():
		raise ValueError("Select a project directory.")
	if (path / "project.godot").is_file():
		return "Godot"
	if (path / "Assets").is_dir() and (path / "ProjectSettings").is_dir():
		return "Unity"
	if any(path.glob("*.uproject")):
		return "Unreal"
	if (path / "package.json").is_file() or (path / "index.html").is_file():
		return "Web"
	for name in ("requirements.txt", "pyproject.toml", "main.py", "game.py"):
		file: Path = path / name
		if file.is_file() and not file.is_symlink() and file.resolve() == file:
			with file.open("rb") as stream:
				if b"pygame" in stream.read(65536).lower():
					return "Pygame"
	if any(path.glob("*.py")):
		return "Python"
	return "Custom or unknown"
