from pathlib import Path

def repository(path: Path) -> tuple[str, Path]:
	for folder in (path, *path.parents):
		git: bool = (folder / ".git").exists()
		svn: bool = (folder / ".svn").is_dir()
		if git and svn:
			return "mixed", folder
		if git:
			return "git", folder
		if svn:
			return "svn", folder
	return "", path

def guidance(path: Path) -> str:
	kind, root = repository(path)
	if kind == "mixed":
		return f"Both Git and SVN markers exist at {root}. Clarify the intended repository before changes."
	if kind:
		return f"Detected {kind.upper()} at {root}. Use {kind}_status and the {kind}_ tools for this working copy. Check nested repositories separately."
	return "No Git or SVN working copy detected here. Check the target folder before choosing version control."
