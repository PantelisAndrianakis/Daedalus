import threading
from pathlib import Path

from ._packets import execute

NAME: str = 'analyze_pcap'
DESCRIPTION: str = 'Summarize IP traffic from a local PCAP or single-interface PCAPNG capture without returning packet contents.'
PARAMETERS: dict = {'path': ('string', 'Absolute capture file path'), 'ip': ('string?', 'Match either endpoint IP'), 'port': ('integer?', 'Match either TCP or UDP port')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
