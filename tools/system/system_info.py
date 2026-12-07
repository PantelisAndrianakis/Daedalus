import threading
from pathlib import Path
import platform

import psutil
from psutil._ntuples import sdiskusage, svmem

NAME: str = "system_info"
DESCRIPTION: str = "Report OS, architecture, CPU count, physical memory and home volume space without identifiers."
PARAMETERS: dict = {}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	memory: svmem = psutil.virtual_memory()
	disk: sdiskusage = psutil.disk_usage(str(Path.home()))
	return f"{platform.system()} {platform.release()} {platform.machine()}\nLogical CPUs: {psutil.cpu_count()}\nAvailable memory: {memory.available} of {memory.total} bytes\nFree home volume space: {disk.free} of {disk.total} bytes"
