import os
import signal
import subprocess
import tempfile
import time
import threading
from pathlib import Path

from ..coding_tools import Cancelled, WINDOWS

NAME: str = "run_command"
DESCRIPTION: str = "Run one non-interactive {shell} command, for example a build or test. Use dedicated tools for file operations."
PARAMETERS: dict = {
	"path": ("string?", "Absolute project folder. Defaults to the selected working folder or temporary storage. Drive roots use chat temporary storage."),
	"command": ("string", "Windows PowerShell command"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	command: str = args["command"]
	args: list[str] = ["/bin/sh", "-c", command]
	if WINDOWS:
		executable: Path = Path(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
		args = [str(executable), "-NoProfile", "-NonInteractive", "-Command", command]

	with tempfile.TemporaryFile() as output:
		process: subprocess.Popen = subprocess.Popen(args, cwd=path, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, start_new_session=not WINDOWS, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
		deadline: float = time.monotonic() + 120
		while process.poll() is None:
			if stop.wait(0.1) or time.monotonic() >= deadline or os.fstat(output.fileno()).st_size > 8388608:
				if WINDOWS:
					subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "taskkill.exe"), "/T", "/F", "/PID", str(process.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
				else:
					os.killpg(process.pid, signal.SIGKILL)

				process.wait(timeout=5)
				if stop.is_set():
					raise Cancelled("Command stopped.")
				raise ValueError("Command exceeded the 120 second or 8 MiB output limit.")

		length: int = output.tell()
		output.seek(max(0, length - 6000))
		return f"Exit {process.returncode}\n" + ("[last 6000 bytes]\n" if length > 6000 else "") + output.read(6000).decode("utf-8", "replace")
