import threading
from pathlib import Path

NAME: str = "context_usage"
DESCRIPTION: str = "Estimate the current request's context use and remaining capacity, when known."
PARAMETERS: dict = {

}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return args["_services"]["context_usage"]()
