import threading
from pathlib import Path

NAME: str = "finish_goal"
DESCRIPTION: str = "Finish with a final answer and a quote from the latest successful verification. For a blocker, report it explicitly."
PARAMETERS: dict = {
	"answer": ("string", "Final answer or concrete blocker"),
	"evidence": ("string?", "Exact excerpt from the latest successful verification output"),
	"blocked": ("boolean?", "True only if user input or external intervention is needed"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	goal = args["_goal"]
	answer: str = args["answer"].strip()
	if not answer:
		raise ValueError("Provide a final answer.")
	if args.get("blocked"):
		goal.reason = "Goal blocked. " + answer
		return goal.reason

	quote: str = args.get("evidence", "").strip()
	if not goal.criteria or not goal.evidence or len(quote) < min(6, len(goal.evidence.strip())) or not quote or quote not in goal.evidence:
		raise ValueError("Set criteria, verify the result and quote a matching excerpt from check_goal.")
	goal.answer = answer + "\n\nVerification (" + goal.source + "): " + quote[:500]
	return goal.answer
