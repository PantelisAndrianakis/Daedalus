import threading
from pathlib import Path

NAME: str = "stop_agent"
DESCRIPTION: str = "Cancel a running investigation without stopping the parent chat."
PARAMETERS: dict = {
	"agent_id": ("string", "Agent ID returned by spawn_agent"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	agent = args["_services"]["team"].agent(args["agent_id"])
	if agent.done.is_set():
		return agent.state
	agent.stop.set()
	return "Cancellation requested."
