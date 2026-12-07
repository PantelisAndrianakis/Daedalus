import threading
from pathlib import Path

NAME: str = "update_plan"
DESCRIPTION: str = "Show the user a checklist of your plan above your reply and keep it current. For work of three or more steps, call this first with every step, then again with current raised as each step starts. Steps before current show as done; current greater than the step count marks everything done."
PARAMETERS: dict = {
	"steps": ("string?", "The whole plan, one short imperative step per line, at most 12. Omit to keep the steps already shown"),
	"current": ("integer", "Number of the step now in progress, counting from 1"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	steps: list[str] | None = None
	if "steps" in args:
		steps = [line.strip().lstrip("-*0123456789.) ").strip() for line in args["steps"].splitlines()]
		steps = [step[:120] for step in steps if step]
		if not 1 <= len(steps) <= 12:
			raise ValueError("Give 1 to 12 steps, one per line.")
	state: dict = args["_service"](steps, args["current"])
	count: int = len(state["steps"])
	if state["current"] > count:
		return f"Plan shown: all {count} steps done."
	return f"Plan shown: step {state['current']} of {count} in progress: {state['steps'][state['current'] - 1]}"
