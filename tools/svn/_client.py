import os
import shutil
import stat
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from .._vcs import repository
from ..coding._history import capture, recordEdit
from ..coding_tools import Cancelled, WINDOWS

def local(root: Path, value: str) -> str:
	item: Path = Path(value)
	if not value.strip() or item.anchor or ":" in value or any(ord(char) < 32 for char in value):
		raise ValueError("Choose a relative working copy path.")
	for part in item.parts:
		if part.lower().rstrip(" ") in ("..", ".svn", ".git") or part.rstrip(" .") != part:
			raise ValueError("Invalid path or repository metadata target.")
	target: Path = root / item
	if target.resolve() != target or target.is_symlink():
		raise ValueError("Linked targets are not supported.")
	if not item.parts:
		return "."
	return "./" + item.as_posix() + ("@" if "@" in value else "")

def execute(name: str, path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	action: str = name[4:]
	admin: bool = action == "init"
	program: str = "svnadmin" if admin else "svn"
	executable: str | None = shutil.which(program, mode=os.X_OK)
	if not executable or not Path(executable).is_absolute() or Path(executable).parent == Path.cwd():
		raise ValueError(f"Install {program} and add it to PATH.")
	if action in ("init", "checkout"):
		if path.exists() or not path.parent.is_dir():
			raise ValueError("Select a new destination under an existing directory.")
		cwd: Path = path.parent
	else:
		cwd = path
		if not path.is_dir() or repository(path)[0] != "svn":
			raise ValueError("Choose an SVN working copy folder.")

	url: str = args.get("url", "")
	if "url" in args:
		parts = urlsplit(url)
		if parts.scheme not in ("https", "http", "svn", "svn+ssh", "file") or parts.username is not None or parts.query or parts.fragment or "\\" in url or any(char.isspace() for char in url):
			raise ValueError("Use a repository URL without credentials, query or fragment.")
		if parts.scheme == "file":
			if parts.netloc or not parts.path.startswith("/"):
				raise ValueError("Expected a local file:/// URL.")
		elif not parts.hostname:
			raise ValueError("Missing repository host.")
		if "@" in url:
			raise ValueError("Use %40 for literal @ in repository URLs.")

	target: str = local(path, args.get("target", "."))
	if target == "." and action in ("delete", "move", "add", "revert", "restore", "resolve", "lock", "unlock"):
		raise ValueError("Choose an individual working copy item.")
	if args.get("revision", 0) < 0 or args.get("base", 0) < 0:
		raise ValueError("SVN revisions must be nonnegative.")
	revision: str = str(args.get("revision", "HEAD"))
	options: list[str] = []
	targets: list[str] = [target]
	verb: str = action
	if admin:
		verb = "create"
		targets = [str(path)]
	elif action in ("checkout", "switch", "update"):
		options = ["--ignore-externals", "-r", revision]
		if action == "checkout":
			targets = [url, str(path)]
		else:
			options.extend(["--accept", "postpone"])
			if action == "switch":
				targets = [url, "."]
	elif action == "commit":
		if not args["message"].strip():
			raise ValueError("Supply a commit message.")
		targets = [local(path, line) for line in args["files"].splitlines()]
		if not targets:
			raise ValueError("Choose explicit commit targets.")
		options = ["--depth", "empty", "--no-unlock", "-m", args["message"]]
	elif action == "move":
		local(path, args["to"])
		if (path / args["to"]).exists():
			raise ValueError("Destination already exists.")
		targets.append("./" + Path(args["to"]).as_posix())
	elif action in ("diff", "compare"):
		verb = "diff"
		options = ["--internal-diff"]
		if action == "compare":
			options.extend(["-r", f"{args['base']}:{revision}"])
	elif action in ("show", "restore", "blame"):
		verb = "blame" if action == "blame" else "cat"
		options = ["-r", revision]
	elif action == "log":
		limit: int = args.get("limit", 10)
		if limit < 1:
			raise ValueError("Choose a positive revision count.")
		options = ["--limit", str(limit)]
	elif action == "merge":
		if ("base" in args) != ("revision" in args):
			raise ValueError("Supply both revisions or neither.")
		if "base" in args:
			options.extend(["-r", f"{args['base']}:{revision}"])
		if not args.get("apply"):
			options.append("--dry-run")
		options.extend(["--accept", "postpone"])
		targets = [url, "."]
	elif action == "resolve":
		if args["accept"] not in ("working", "mine-full", "theirs-full", "base", "mine-conflict", "theirs-conflict"):
			raise ValueError("Choose a noninteractive resolution.")
		options = ["--accept", args["accept"]]

	command: list[str] = [executable, verb]
	if not admin:
		command.extend(["--non-interactive", "--no-auth-cache"])
	command.extend(options)
	command.extend(["--", *targets])

	def invoke() -> bytes:
		if stop.is_set():
			raise Cancelled("Stopped.")
		with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
			with subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=output, stderr=errors, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0) as process:
				while process.poll() is None:
					if stop.wait(0.05):
						process.kill()
						process.wait()
						raise Cancelled("SVN interrupted. Check status before retrying.")
				errors.seek(0)
				warning: bytes = errors.read(12000)
				if process.returncode:
					raise ValueError(warning.decode("utf-8", "replace").strip() or f"SVN exited with {process.returncode}.")
				output.seek(0)
				if action == "restore":
					return output.read()
				data: bytes = output.read(24001)
				if len(data) > 24000:
					data = data[:24000] + b"\n[output truncated]"
				return data + warning

	if action in ("restore", "revert", "resolve"):
		file: Path = path / args["target"]
		if not file.is_file() and not (action == "revert" and not file.exists()):
			raise ValueError("Choose a regular working copy file.")
		before: dict = capture([file])
		if action == "restore":
			content: bytes = invoke()
			if stop.is_set():
				raise Cancelled("Stopped.")
		with recordEdit([file], args["_session"], before) as key:
			if action == "restore":
				with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as stream:
					temp: Path = Path(stream.name)
				try:
					temp.write_bytes(content)
					temp.chmod(stat.S_IMODE(file.stat().st_mode))
					if stop.is_set() or capture([file]) != before:
						raise Cancelled("Stopped or file changed before restore.")
					os.replace(temp, file)
				finally:
					temp.unlink(missing_ok=True)
				result: str = f"Restored {file} from r{revision} locally."
			else:
				result = invoke().decode("utf-8", "replace").strip()
		snapshots.pop(file, None)
		return f"{result}\nFile snapshot {key}"

	output: str = invoke().decode("utf-8", "replace")
	if admin:
		return "Created repository " + path.as_uri()
	if action == "merge" and not args.get("apply"):
		return "Merge preview only.\n" + output
	if action == "show":
		return output
	return output.strip() or f"svn {verb} completed with no output."
