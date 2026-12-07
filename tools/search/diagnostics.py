import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .._symbols import inspectSource
from ..coding_tools import Cancelled, WINDOWS

NAME: str = "diagnostics"
DESCRIPTION: str = "Check Python and Java syntax. Set compile for warnings and compiler errors in one standalone file."
PARAMETERS: dict = {
	"compile": ("boolean?", "Run javac without annotation processors or the Python compiler for one file"),
	"path": ("string", "Absolute file or directory path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not args.get("compile"):
		return inspectSource(NAME, path, args, stop)

	if not path.is_file() or path.stat().st_size > 1000000 or path.suffix.lower() not in (".py", ".java"):
		raise ValueError("Select one Python or Java source file up to 1 MB.")

	with tempfile.TemporaryDirectory(prefix="daedalus-check-") as folder:
		if path.suffix.lower() == ".java":
			javac: str | None = shutil.which("javac")
			if not javac:
				raise ValueError("Install a JDK and add javac to PATH.")
			command: list[str] = [javac, "-proc:none", "-Xlint:all", "-Xmaxerrs", "20", "-Xmaxwarns", "20", "-encoding", "UTF-8", "-classpath", folder, "-sourcepath", folder, "-d", folder, str(path)]
		else:
			import sys
			command = [sys.executable, "-I", "-S", "-Wall", "-c", "import sys; compile(sys.stdin.buffer.read(),sys.argv[1],'exec')", str(path)]

		environment: dict = os.environ.copy()
		for key in ("JAVA_TOOL_OPTIONS", "JDK_JAVAC_OPTIONS", "_JAVA_OPTIONS", "CLASSPATH"):
			environment.pop(key, None)

		with path.open("rb") as source, tempfile.TemporaryFile() as output:
			with subprocess.Popen(command, cwd=folder, env=environment, stdin=source, stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0) as process:
				deadline: float = time.monotonic() + 30
				while process.poll() is None:
					if stop.wait(0.1) or time.monotonic() > deadline:
						process.kill()
						if stop.is_set():
							raise Cancelled("Compiler stopped.")
						raise ValueError("Compiler timed out.")

				output.seek(0)
				return f"Compiler exit {process.returncode}\n" + output.read(12000).decode("utf-8", "replace")
