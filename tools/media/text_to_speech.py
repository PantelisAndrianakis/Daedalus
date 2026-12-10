import threading
from pathlib import Path

NAME: str = "text_to_speech"
DESCRIPTION: str = "Read text aloud through the speakers with the system voice, or save it as a spoken WAV file when path is given. Use when the user asks to hear something or wants narration as a file."
PARAMETERS: dict = {
	"text": ("string", "What to say, in plain sentences, up to 6000 characters"),
	"path": ("string?", "Absolute path of a new .wav file to write instead of playing the speech"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if path is None:
		args["_service"](args["text"], None)
		return "Speaking it now."
	if path.suffix.lower() != ".wav" or path.exists():
		raise ValueError("Choose a new .wav file.")
	args["_service"](args["text"], path)
	return f"Saved {path.stat().st_size:,} bytes of speech to {path}."
