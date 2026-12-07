"""Detect hardware and recommend inference presets."""
import ctypes
import os
import subprocess

from core.config import AUTO_PRESET, HERE, IS_WINDOWS, NO_WINDOW

# Filled by detectSystem(); serverArgs() reads the physical core count from it.
SYSTEM: dict = {}

class MemoryStatus(ctypes.Structure):
	_fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

def detectSystem(modelsDir: str) -> dict:
	"""GPU, VRAM, RAM, CPU cores and the disk type (SSD/HDD) of the models folder."""
	threads: int = os.cpu_count() or 4
	info: dict = {"gpu": "", "vram_total_gb": 0.0, "vram_free_gb": 0.0, "driver": "", "cores": threads, "threads": threads, "disk": "Unknown", "ram_total_gb": 0.0, "ram_free_gb": 0.0}
	try:
		gpu: list[str] = runText(["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"]).splitlines()[0].split(", ")
		info |= {"gpu": gpu[0], "vram_total_gb": int(gpu[1]) / 1024, "vram_free_gb": int(gpu[2]) / 1024, "driver": gpu[3]}
	except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
		pass  # No NVIDIA GPU or driver.
	info |= detectWindows(modelsDir) if IS_WINDOWS else detectLinux(modelsDir)
	return info

def runText(args: list[str]) -> str:
	return subprocess.run(args, capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW).stdout

def detectWindows(modelsDir: str) -> dict:
	found: dict = {}
	memory: MemoryStatus = MemoryStatus()
	memory.dwLength = ctypes.sizeof(MemoryStatus)
	ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
	found |= {"ram_total_gb": memory.ullTotalPhys / 1024**3, "ram_free_gb": memory.ullAvailPhys / 1024**3}
	lines: list[str] = runText(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Processor | Measure-Object NumberOfCores -Sum).Sum; $n = (Get-Partition -DriveLetter '{os.path.join(HERE, modelsDir)[0]}').DiskNumber; (Get-PhysicalDisk | Where-Object DeviceId -eq \"$n\").MediaType"]).split()
	if lines and lines[0].isdigit():
		found["cores"] = int(lines[0])
	if len(lines) > 1:
		found["disk"] = lines[1]
	return found

def detectLinux(modelsDir: str) -> dict:
	found: dict = {}
	with open("/proc/meminfo", "r", encoding="utf-8") as f:
		meminfo: dict[str, int] = {line.split(":")[0]: int(line.split()[1]) for line in f if len(line.split()) > 1}
	found |= {"ram_total_gb": meminfo.get("MemTotal", 0) / 1024**2, "ram_free_gb": meminfo.get("MemAvailable", 0) / 1024**2}
	try:
		cores: set[str] = {line for line in runText(["lscpu", "-p=CORE,SOCKET"]).splitlines() if not line.startswith("#")}
		if cores:
			found["cores"] = len(cores)
		folder: str = os.path.join(HERE, modelsDir)
		while not os.path.exists(folder):
			folder = os.path.dirname(folder)
		rotational: str = runText(["lsblk", "-ndo", "ROTA", runText(["findmnt", "-no", "SOURCE", "--target", folder]).strip()]).strip()
		found["disk"] = {"0": "SSD", "1": "HDD"}.get(rotational[:1], "Unknown")
	except (OSError, subprocess.TimeoutExpired):
		pass  # lscpu or lsblk missing: keep the defaults.
	return found

def describeSystem(info: dict) -> list[str]:
	"""One summary line, a recommendation, then any warnings."""
	lines: list[str] = [f"System: {info['gpu'] or 'no NVIDIA GPU'}, {info['vram_total_gb']:.1f} GB VRAM ({info['vram_free_gb']:.1f} GB free), {info['ram_total_gb']:.0f} GB RAM ({info['ram_free_gb']:.0f} GB free), {info['cores']} cores / {info['threads']} threads, models folder on {info['disk']}"]
	lines.append(f"Recommended preset: {recommendPreset(info)}")
	if not info["gpu"]:
		lines.append("WARNING: no NVIDIA GPU found. This launcher uses the CUDA build of llama.cpp.")
	if info["gpu"] and info["vram_total_gb"] - info["vram_free_gb"] > 1.5:
		lines.append(f"WARNING: other programs use {info['vram_total_gb'] - info['vram_free_gb']:.1f} GB of VRAM. Close them, or the model may spill into shared memory and run slowly.")
	if info["disk"] == "HDD":
		lines.append("WARNING: the models folder is on a hard drive. Models that read from disk while generating (like Qwen4's embedding table) run much slower than from an SSD.")
	return lines

def recommendPreset(info: dict) -> str:
	if info["vram_total_gb"] >= 22:
		return AUTO_PRESET
	if info["vram_total_gb"] >= 7:
		return "MoE low VRAM (expert cache) + MTP"
	if info["gpu"]:
		return "4 GB VRAM (MoE experts in RAM)"
	return "Auto fit (llama.cpp decides)"
