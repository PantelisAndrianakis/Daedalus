import threading
from pathlib import Path

NAME: str = "asset_audit"
DESCRIPTION: str = "Check up to 1024 immediate image assets for decoding errors, exact duplicates and non-power-of-two sizes."
PARAMETERS: dict = {
	"path": ("string", "Absolute asset directory"),
	"references": ("string?", "Expected image filenames, one per line, to flag missing and unreferenced images"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import hashlib
	import json
	from ._images import readImage

	seen: dict[str, str] = {}
	issues: list = []
	names: set[str] = set()
	count: int = 0
	for file in path.iterdir():
		if stop.is_set():
			raise ValueError("Stopped.")

		if file.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
			continue

		names.add(file.name)
		count += 1
		if count > 1024:
			raise ValueError("Use a directory with at most 1024 images.")

		try:
			width, height = readImage(file).size
			if width & (width - 1) or height & (height - 1):
				issues.append([file.name, "Non-power-of-two dimensions"])

			digest: str = hashlib.sha256(file.read_bytes()).hexdigest()
			if digest in seen:
				issues.append([file.name, "Duplicate of " + seen[digest]])
			else:
				seen[digest] = file.name
		except (OSError, ValueError) as error:
			issues.append([file.name, str(error)])
	if "references" in args:
		expected: set[str] = {line.strip() for line in args["references"].splitlines() if line.strip()}
		for missing in sorted(expected - names):
			issues.append([missing, "Missing reference"])
		for extra in sorted(names - expected):
			issues.append([extra, "Not in supplied references"])
	return json.dumps({"images": count, "issueCount": len(issues), "issues": issues[:100]})
