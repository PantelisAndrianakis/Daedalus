import threading
from pathlib import Path
import json

NAME: str = "check_goal"
DESCRIPTION: str = "Report goal progress, and latest verification result."
PARAMETERS: dict = {

}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	goal = args["_goal"]
	return json.dumps({"criteria": goal.criteria, "progress": goal.note, "turn": goal.iteration, "check": goal.source, "evidence": goal.evidence[:1600], "can_retry": bool(goal.failed)}, ensure_ascii=False)
