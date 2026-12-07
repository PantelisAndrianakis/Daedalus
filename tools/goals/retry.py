import threading
from pathlib import Path

NAME: str = "retry"
DESCRIPTION: str = "Retry only the last failed tool using its original arguments and normal permissions. Never retry refusals."
PARAMETERS: dict = {

}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return args["_retry"]()
