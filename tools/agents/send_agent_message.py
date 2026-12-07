import threading
from pathlib import Path

NAME: str = "send_agent_message"
DESCRIPTION: str = "Queue follow-up instructions for a running agent."
PARAMETERS: dict = {
	"agent_id": ("string", "Agent ID returned by spawn_agent"),
	"message": ("string", "Follow-up question"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return args["_services"]["team"].message(args["agent_id"], args["message"])
