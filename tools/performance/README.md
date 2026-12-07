# Game performance and engine checks

Each tool returns JSON. For file inputs, pass an absolute path to a completed UTF-8 CSV with a header, at most 64 MiB and 500,000 records. Use a fresh file per run. Check that the engine finished and emitted the expected number of records. The reader cannot detect stale or incomplete runs that end at a record boundary.

## Measurements

- `fps_monitor(path)` reads positive milliseconds from `frameMs`, `MsBetweenPresents` or `FrameTime` in that order. Export one game process and swap chain. Average frames per second equals 1000 divided by the mean interval. The 95th and 99th percentiles use nearest ranks. Presentation intervals measure submission cadence and can differ from displayed frame times.
- `memory_monitor(pid, samples=1)` uses the game process ID. It reports the last and peak resident bytes and the change from first to last reading. A rise alone cannot establish a leak.
- `gpu_monitor(gpu=0, samples=1)` queries NVIDIA device utilization and video memory across all processes. It requires `nvidia-smi.exe` in Windows System32 or `/usr/bin/nvidia-smi` on Linux. Unsupported devices and missing counters produce errors.
- Both live monitors accept 1 to 30 readings with one second between queries. Peaks cover sampled values only.
- `performance_report(current, baseline)` takes JSON strings containing up to 64 numeric metrics each. Omit the baseline for a single run. For comparisons use matching keys, units, hardware and workloads. The report subtracts baseline from current and excludes identifiers and sample counts from deltas.

## Engine assertions

In the game's test harness, record a row after each simulation step under test. Obtain expected values from the scenario and actual values from the engine. These tools evaluate traces and do not run a simulation.

- For `collision_test(path)`, write `case,expected,actual`. Use lowercase `true` or `false` for whether the target pair made contact. Include both expected hits and expected misses.
- For `physics_test(path)`, write `case,expected,actual,tolerance`. Record one scalar per row in consistent units. The absolute difference must be within the nonnegative tolerance, inclusive.

Both tools return `checked`, `failed` and up to ten `failures`. Empty traces and malformed rows are errors. A passing run requires all intended cases and zero failures.

From the repository root, this PowerShell check exercises the live process monitor.

```powershell
python -B -c "import os, threading, json; from tools.performance.memory_monitor import run; assert json.loads(run(None, {'pid': os.getpid()}, threading.Event(), {}))['rssBytes'] > 0"
```
