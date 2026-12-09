"""Write sandbox for shell commands: the command reads anything and uses the network, but writes only inside the folders it is given.

Windows runs it at Low integrity, which needs no administrator rights: the folders are labelled Low once, everything else on disk stays out of reach for writing.
Linux uses bubblewrap. Run as a script, this file is the Windows launcher: it lowers itself, then starts the command, which inherits the level.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS: bool = os.name == "nt"
_labelled: set[Path] = set()

def wrap(arguments: list[str], folder: Path, scratch: Path) -> list[str]:
	"""Command line that runs arguments able to write only inside folder and scratch. Raises ValueError when this machine or folder cannot be sandboxed."""
	folders: list[Path] = [folder.resolve(), scratch.resolve()]
	for target in folders:
		# Labelling a folder that holds the user profile would open the whole profile to every low integrity program.
		if target.parent == target or Path.home().resolve().is_relative_to(target):
			raise ValueError(f"Sandbox refused: {target} is a drive root or holds your user profile. Pick a project folder.")
	if WINDOWS:
		for target in folders:
			if target not in _labelled:
				# ponytail: the label stays on the folder afterwards, so other low integrity programs can write there too; remove with icacls /setintegritylevel Medium.
				if subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "icacls.exe"), str(target), "/setintegritylevel", "(OI)(CI)Low"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).returncode:
					raise ValueError(f"Sandbox unavailable: {target} cannot be labelled writable for sandboxed commands.")
				_labelled.add(target)
		return [sys.executable, "-I", __file__, str(folders[1]), *arguments]
	launcher: str | None = shutil.which("bwrap")
	if not launcher:
		raise ValueError("Sandbox unavailable: install bubblewrap (bwrap).")
	return [launcher, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--bind", str(folders[0]), str(folders[0]), "--bind", str(folders[1]), str(folders[1]), "--setenv", "TMPDIR", str(folders[1]), "--die-with-parent", *arguments]

if __name__ == "__main__":
	import ctypes
	from ctypes import wintypes

	class SidAndAttributes(ctypes.Structure):
		_fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

	advapi: ctypes.WinDLL = ctypes.WinDLL("advapi32", use_last_error=True)
	kernel: ctypes.WinDLL = ctypes.WinDLL("kernel32", use_last_error=True)
	kernel.GetCurrentProcess.restype = wintypes.HANDLE
	advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
	advapi.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
	advapi.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
	advapi.GetLengthSid.argtypes = [ctypes.c_void_p]
	token: wintypes.HANDLE = wintypes.HANDLE()
	sid: ctypes.c_void_p = ctypes.c_void_p()
	# TOKEN_ADJUST_DEFAULT, the Low mandatory level, SE_GROUP_INTEGRITY, TokenIntegrityLevel. A process may always lower its own level and never raise it back.
	if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0080, ctypes.byref(token)) or not advapi.ConvertStringSidToSidW("S-1-16-4096", ctypes.byref(sid)):
		sys.exit("Sandbox failed to start: error %d" % ctypes.get_last_error())
	label: SidAndAttributes = SidAndAttributes(sid, 0x20)
	# Never run the command unsandboxed when lowering fails.
	if not advapi.SetTokenInformation(token, 25, ctypes.byref(label), ctypes.sizeof(label) + advapi.GetLengthSid(sid)):
		sys.exit("Sandbox failed to start: error %d" % ctypes.get_last_error())
	# The usual temp folder sits in the user profile, which is no longer writable.
	os.environ["TEMP"] = sys.argv[1]
	os.environ["TMP"] = sys.argv[1]
	sys.exit(subprocess.call(sys.argv[2:]))
