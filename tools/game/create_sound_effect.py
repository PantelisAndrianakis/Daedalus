import threading
from pathlib import Path

from ..coding_tools import Cancelled

NAME: str = "create_sound_effect"
DESCRIPTION: str = "Synthesize a single non-musical noise effect to mono PCM WAV. No score, melody or imported audio."
PARAMETERS: dict = {
	"path": ("string", "Absolute path of a new output file. Existing files are never replaced."),
	"effect": ("string", "click, impact, wind or whoosh"),
	"duration_ms": ("integer?", "Length in milliseconds, default depends on effect"),
	"seed": ("integer?", "Noise seed for reproducible output"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import math
	import random
	import struct
	import wave

	effect: str = args["effect"]
	durations: dict = {"click": 45, "impact": 420, "wind": 2500, "whoosh": 550}
	if effect not in durations or path.suffix.lower() != ".wav":
		raise ValueError("Choose click, impact, wind or whoosh and a new .wav file.")
	duration: int = args.get("duration_ms", durations[effect])
	if not 1 <= duration <= 60000:
		raise ValueError("Use 1 to 60000 ms for a single sound effect.")
	rng = random.Random(args.get("seed", 0))
	count: int = duration * 48
	data = bytearray(count * 2)
	low: float = 0.0
	for i in range(count):
		if i % 4096 == 0 and stop.is_set():
			raise Cancelled("Sound effect stopped.")
		t: float = i / (count - 1)
		noise: float = rng.uniform(-1, 1)
		swell: float = math.sin(math.pi * t)
		alpha: float = 0.04
		if effect == "whoosh":
			alpha += 0.4 * swell ** 4
		low += alpha * (noise - low)
		if effect == "click":
			sample: float = (noise - low) * math.exp(-10 * t)
		elif effect == "impact":
			sample = low * 4 * math.exp(-6 * t) + noise * math.exp(-45 * t)
		elif effect == "wind":
			sample = low * 2 * swell ** 0.5
		else:
			sample = low * swell ** 2
		struct.pack_into("<h", data, 2 * i, int(29000 * math.tanh(sample)))
	with path.open("xb") as stream:
		with wave.open(stream, "wb") as audio:
			audio.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
			audio.writeframes(data)
	return f"Created {duration} ms {effect} sound at {path}"
