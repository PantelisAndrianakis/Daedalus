import threading
from pathlib import Path

NAME: str = "wait_agent"
DESCRIPTION: str = "Wait for and collect an investigation result."
PARAMETERS: dict = {
	"agent_id": ("string", "Agent ID returned by spawn_agent"),
	"seconds": ("integer?", "1 to 300 seconds, default 30"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return args["_services"]["team"].wait(args["agent_id"], args.get("seconds", 30), stop)
