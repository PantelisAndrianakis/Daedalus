import threading
from pathlib import Path

NAME: str = "set_goal"
DESCRIPTION: str = "Set the completion criteria for the current user goal without changing its objective."
PARAMETERS: dict = {
	"criteria": ("string", "Observable success conditions"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	goal = args["_goal"]
	criteria: str = args["criteria"].strip()
	if not criteria:
		raise ValueError("Provide criteria.")
	if goal.criteria and criteria != goal.criteria:
		raise ValueError("The criteria are already set.")
	goal.criteria = criteria
	goal.save(goal.snapshot())
	return "Criteria saved."
