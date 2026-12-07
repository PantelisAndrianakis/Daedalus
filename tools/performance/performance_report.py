import threading
from pathlib import Path
import json
from math import isfinite

NAME: str = "performance_report"
DESCRIPTION: str = "Summarize numeric monitor output and compare matching metrics against an optional baseline. Delta is current minus baseline."
PARAMETERS: dict = {
	"current": ("string", "JSON object of numeric metrics from one or more monitors"),
	"baseline": ("string?", "Earlier JSON object with matching metric names"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	report: dict = {}
	for key in ("current", "baseline"):
		if key not in args:
			continue

		data: dict = json.loads(args[key])
		if not isinstance(data, dict) or not data or len(data) > 64:
			raise ValueError("Supply 1 to 64 numeric metrics.")

		for value in data.values():
			if type(value) not in (float, int) or not isfinite(value):
				raise ValueError("Metrics must be finite numbers.")
		report[key] = data

	if "baseline" in report:
		current: dict = report["current"]
		baseline: dict = report["baseline"]
		if current.keys() != baseline.keys():
			raise ValueError("Use matching metrics for both runs.")

		delta: dict = {}
		for metric in current:
			if metric not in ("pid", "gpu", "samples", "frames"):
				delta[metric] = current[metric] - baseline[metric]
		if not delta:
			raise ValueError("No comparable metrics.")
		report["delta"] = delta
	return json.dumps(report, allow_nan=False)
