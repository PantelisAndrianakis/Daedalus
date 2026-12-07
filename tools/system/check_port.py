import threading
from pathlib import Path
import socket

NAME: str = "check_port"
DESCRIPTION: str = "Test one TCP connection without sending application data."
PARAMETERS: dict = {
	"host": ("string?", "Host name or IP, default 127.0.0.1"),
	"port": ("integer", "TCP port from 1 to 65535"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	port: int = args["port"]
	if not 1 <= port <= 65535:
		raise ValueError("Choose port 1 to 65535.")
	try:
		with socket.create_connection((args.get("host", "127.0.0.1"), port), timeout=3):
			return "TCP port open."
	except ConnectionRefusedError:
		return "Connection refused."
	except TimeoutError:
		return "Connection timed out."
