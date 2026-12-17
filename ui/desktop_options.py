"""Desktop diagnostics use local capability checks without capturing audio or images."""
import importlib.util
import os
import shutil
import subprocess
import sys

from core import voice
from core.config import IS_WINDOWS

def diagnostics() -> str:
	checks: dict[str, bool] = {"Speech recognition": voice.installed(), "Local speech model": voice.modelReady(), "Speech output": bool(voice.speakCommand()), "Microphone backend": bool(importlib.util.find_spec("sounddevice")) or bool(shutil.which("parec"))}
	lines: list[str] = ["These checks do not record audio, capture the screen or request access."]
	if not IS_WINDOWS:
		wayland: bool = os.environ.get("XDG_SESSION_TYPE") == "wayland"
		checks["Graphical session"] = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
		if wayland:
			checks["Wayland screenshots (Spectacle)"] = bool(shutil.which("spectacle"))
			checks["KDE switching (kdotool)"] = bool(shutil.which("kdotool"))
			lines.append("KDE asks for keyboard permission at first use.")
		else:
			checks["X11 screenshots (ImageMagick)"] = bool(shutil.which("import"))
			checks["X11 switching (xdotool)"] = bool(shutil.which("xdotool"))
		probe: str = "import dbus,gi; dbus.SessionBus().get_object('org.a11y.Bus','/org/a11y/bus').GetAddress(dbus_interface='org.a11y.Bus',timeout=2)"
		try:
			checks["Linux accessibility bus"] = subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", probe], capture_output=True, timeout=4).returncode == 0
		except (OSError, subprocess.SubprocessError):
			checks["Linux accessibility bus"] = False
	if IS_WINDOWS or os.environ.get("WSL_DISTRO_NAME"):
		python: str = sys.executable if IS_WINDOWS else "python.exe"
		try:
			checks["Windows desktop packages"] = subprocess.run([python, "-B", "-c", "import win32gui, uiautomation, psutil, PIL"], capture_output=True, timeout=6).returncode == 0
		except (OSError, subprocess.SubprocessError):
			checks["Windows desktop packages"] = False
	for name, available in checks.items():
		lines.append(("Ready   " if available else "Missing   ") + name)
	return "\n".join(lines)
