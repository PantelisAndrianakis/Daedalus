import threading
from pathlib import Path

NAME: str = "list_agents"
DESCRIPTION: str = "List parallel investigations in this request and their status."
PARAMETERS: dict = {

}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return args["_services"]["team"].status()
