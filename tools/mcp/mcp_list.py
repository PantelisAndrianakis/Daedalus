import threading
from pathlib import Path

from .._mcp import request

NAME: str = "mcp_list"
DESCRIPTION: str = "List configured MCP servers, or start a named server to list its tools and input schemas."
PARAMETERS: dict = {
	"server": ("string?", "Configured server name"),
	"cursor": ("string?", "Optional nextCursor from a previous list"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return request(args, stop)
