import threading
from pathlib import Path
import json

NAME: str = "list_windows"
DESCRIPTION: str = "List permitted external Windows applications and their window IDs."
PARAMETERS: dict = {

}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from .._desktop import windows

	grant = args["_desktop"]
	items: dict = windows()
	grant.check(stop)
	if grant.target:
		items = {grant.target: items[grant.target]} if grant.target in items else {}
	return json.dumps(items, ensure_ascii=False)
