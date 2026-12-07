import threading
from pathlib import Path

NAME: str = "input_sequence"
DESCRIPTION: str = "Run timed keyboard and pointer steps in the approved window. Limit waits and holds to 60 seconds total."
PARAMETERS: dict = {
	"window": ("string?", "Approved window ID, required in Full control"),
	"steps": ("string", "JSON array of up to 100 steps with action key (key, ms), wait (ms), click or move (client x, y)."),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ._input import sequence

	return sequence(args, stop)
