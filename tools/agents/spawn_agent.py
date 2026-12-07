import threading
from pathlib import Path

NAME: str = "spawn_agent"
DESCRIPTION: str = "Start an independent task on the selected model. Collect with wait_agent before replying."
PARAMETERS: dict = {
	"writable": ("boolean?", "Set true to delegate development edits and commands under Autonomous plus Desktop Full control. Default read-only."),
	"task": ("string", "Specific question including absolute paths and scope"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	services: dict = args["_services"]
	return services["team"].spawn(args["task"], args.get("_worker", services["subagent"]))
