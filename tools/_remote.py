"""Commands on another machine or in a container: over SSH, inside a running Docker container, or in a WSL distribution. Uses the ssh, docker and wsl programs already installed."""
import os
import re
import signal
import subprocess
import tempfile
import threading

WINDOWS: bool = os.name == "nt"
FORMATS: str = "ssh user@host, ssh user@host:2222, docker container-name" + (", wsl Ubuntu" if WINDOWS else "")

def prefix(target: str) -> list[str]:
	"""The program and arguments that run one shell command at the target; the command goes last. Names cannot start with a dash, so none is read as an option."""
	kind, _space, rest = " ".join(target.split()).partition(" ")
	if kind == "ssh":
		match: re.Match | None = re.fullmatch(r"((?:[A-Za-z0-9_][A-Za-z0-9._-]*@)?[A-Za-z0-9][A-Za-z0-9.-]*)(?::(\d{1,5}))?", rest)
		if match:
			# BatchMode: a key must sign in; a password prompt would hang with nobody to answer it.
			return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", *(["-p", match[2]] if match[2] else []), match[1]]
	if kind in ("docker", "wsl") and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", rest) and (kind == "docker" or WINDOWS):
		return ["docker", "exec", rest, "sh", "-c"] if kind == "docker" else ["wsl", "-d", rest, "--", "sh", "-c"]
	raise ValueError("Write the target as one of: " + FORMATS)

def run(target: str, command: str, stop: threading.Event, seconds: float = 0) -> str:
	"""Exit code and output of command at target. seconds limits the run; 0 waits until it ends or stop is set."""
	arguments: list[str] = prefix(target) + [command]
	with tempfile.TemporaryFile() as output:
		# WSL_UTF8: wsl.exe prints its own errors as UTF-16 without it.
		try:
			process: subprocess.Popen = subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, start_new_session=not WINDOWS, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0, env={**os.environ, "WSL_UTF8": "1"})
		except OSError:
			raise ValueError(f"The {arguments[0]} program is not installed or not on PATH.") from None
		waited: float = 0
		while process.poll() is None:
			if stop.wait(0.1) or (seconds and waited >= seconds):
				if WINDOWS:
					subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "taskkill.exe"), "/T", "/F", "/PID", str(process.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
				else:
					os.killpg(process.pid, signal.SIGKILL)
				process.wait(timeout=5)
				raise ValueError("Stopped." if stop.is_set() else f"No answer in {seconds:.0f} seconds.")
			waited += 0.1
		output.seek(0)
		text: str = output.read().decode("utf-8", "replace")
	if arguments[0] == "ssh" and process.returncode == 255:
		text += "\nSSH could not connect. Sign-in must work without a password: set up a key, and connect once by hand in a terminal to accept the host key."
	return f"Exit {process.returncode}\n{text}"

if __name__ == "__main__":
	assert prefix("ssh dev@192.0.2.10") == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "dev@192.0.2.10"]
	assert prefix(" ssh  box.example.com:2222 ")[-3:] == ["-p", "2222", "box.example.com"] and prefix("docker web_1") == ["docker", "exec", "web_1", "sh", "-c"]
	for bad in ("ssh -oProxyCommand=calc host", "ssh user@-host", "ssh a b", "ssh host:port", "docker --privileged", "docker a;b", "telnet host", "ssh", ""):
		try:
			prefix(bad)
		except ValueError:
			continue
		raise AssertionError(bad)
	print("remote ok")
