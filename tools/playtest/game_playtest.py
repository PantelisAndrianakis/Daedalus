import threading
from pathlib import Path

NAME: str = "game_playtest"
DESCRIPTION: str = "Run a timed input sequence with required assert_changed or assert_stable steps. Optional threshold is mean RGB difference percent from initial or previous assertion frame, default 1."
PARAMETERS: dict = {
	"window": ("string?", "Approved window ID, required in Full control"),
	"steps": ("string", "JSON array of up to 100 steps with action key (key, ms), wait (ms), click or move (client x, y). Include at least one assertion action."),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ._input import sequence

	return sequence(args, stop, True)
