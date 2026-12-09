import os
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from .. import _sandbox
from ..coding_tools import Cancelled, WINDOWS

NAME: str = "run_command"
DESCRIPTION: str = "Run one non-interactive {shell} command, for example a build or test. Use dedicated tools for file operations."
PARAMETERS: dict = {
	"path": ("string?", "Absolute project folder. Defaults to the selected working folder or temporary storage. Drive roots use chat temporary storage."),
	"command": ("string", "Windows PowerShell command"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	command: str = args["command"]
	sandbox: str = args.get("_sandbox", "")
	args: list[str] = ["/bin/sh", "-c", command]
	if WINDOWS:
		executable: Path = Path(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
		args = [str(executable), "-NoProfile", "-NonInteractive", "-Command", command]
	if sandbox:
		args = _sandbox.wrap(args, path, Path(sandbox))

	with tempfile.TemporaryFile() as output:
		process: subprocess.Popen = subprocess.Popen(args, cwd=path, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, start_new_session=not WINDOWS, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
		while process.poll() is None:
			if stop.wait(0.1):
				if WINDOWS:
					subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "taskkill.exe"), "/T", "/F", "/PID", str(process.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
				else:
					os.killpg(process.pid, signal.SIGKILL)

				process.wait(timeout=5)
				raise Cancelled("Command stopped.")

		output.seek(0)
		return f"Exit {process.returncode}\n" + output.read().decode("utf-8", "replace")
