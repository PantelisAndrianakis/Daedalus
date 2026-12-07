import threading
from pathlib import Path
import os
import subprocess
import json

from ..coding_tools import Cancelled

NAME: str = "gpu_monitor"
DESCRIPTION: str = "Sample device-wide NVIDIA utilization and video memory via the installed nvidia-smi utility."
PARAMETERS: dict = {
	"gpu": ("integer?", "Device index, default 0"),
	"samples": ("integer?", "1 to 30 readings one second apart, default 1"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	gpu: int = args.get("gpu", 0)
	if gpu < 0:
		raise ValueError("Choose a nonnegative device index.")

	utility: Path = Path("/usr/bin/nvidia-smi")
	if os.name == "nt":
		utility = Path(os.environ["SystemRoot"], "System32", "nvidia-smi.exe")
	if not utility.is_file():
		raise ValueError(f"NVIDIA telemetry unavailable. Missing {utility}.")

	usage: list[int] = []
	memory: list[int] = []
	samples: int = args.get("samples", 1)
	if not 1 <= samples <= 30:
		raise ValueError("Choose 1 to 30 samples.")

	for index in range(samples):
		if stop.wait(1 if index else 0):
			raise Cancelled("Stopped.")

		result: subprocess.CompletedProcess = subprocess.run([str(utility), "-i", str(gpu), "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
		if result.returncode:
			raise ValueError(f"NVIDIA query failed for device {gpu}. Check the driver and device index.")

		load, used, total = result.stdout.strip().split(",")
		usage.append(int(load))
		memory.append(int(used))
	return json.dumps({"gpu": gpu, "samples": samples, "meanGpuPercent": sum(usage) / samples, "peakGpuPercent": max(usage), "peakMemoryMiB": max(memory), "totalMemoryMiB": int(total)})
