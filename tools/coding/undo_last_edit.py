import threading
from pathlib import Path
from ._recover import recover

NAME: str = "undo_last_edit"
DESCRIPTION: str = "Reverse the latest successful file edit in this chat after review. Refuse if files changed."
PARAMETERS: dict = {

}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return recover(NAME, args, stop, snapshots)
