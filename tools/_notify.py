"""Show a desktop notification through the operating system."""
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

# Windows takes a toast sender's name and icon from a Start Menu shortcut carrying the same app id.
APP_ID: str = "Daedalus"
POWERSHELL_ID: str = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"
ROOT: Path = Path(__file__).resolve().parent.parent
ICON: Path = ROOT / "media" / "daedalus.png"
WINDOWS_ICON: Path = ROOT / "media" / "daedalus.ico"

# Windows PowerShell 5.1 projects WinRT; PowerShell 7 does not, so powershell.exe is called by name.
# Text arrives through environment variables and CreateTextNode escapes it, so nothing the model writes reaches the script.
_TOAST: str = (
	"$ErrorActionPreference = 'Stop'\n"
	"[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null\n"
	"$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)\n"
	"$nodes = $xml.GetElementsByTagName('text')\n"
	"$nodes.Item(0).AppendChild($xml.CreateTextNode($env:DAEDALUS_TOAST_TITLE)) | Out-Null\n"
	"$nodes.Item(1).AppendChild($xml.CreateTextNode($env:DAEDALUS_TOAST_TEXT)) | Out-Null\n"
	"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:DAEDALUS_TOAST_APP).Show([Windows.UI.Notifications.ToastNotification]::new($xml))\n"
)
_lock: threading.Lock = threading.Lock()
_last: float = -60.0

START_LINK: Path = Path(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Daedalus.lnk")

def windowsLink(link: Path) -> None:
	"""Write a shortcut that starts Daedalus without a console, carrying its icon and app id."""
	import pythoncom
	from win32com.propsys import propsys, pscon
	from win32com.shell import shell

	pythoncom.CoInitialize()
	try:
		shortcut = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
		windowed: Path = Path(sys.executable).with_name("pythonw.exe")
		shortcut.SetPath(str(windowed if windowed.is_file() else Path(sys.executable)))
		shortcut.SetArguments('"' + str(ROOT / "daedalus.py") + '"')
		shortcut.SetWorkingDirectory(str(ROOT))
		shortcut.SetIconLocation(str(WINDOWS_ICON), 0)
		shortcut.SetDescription("Daedalus coding agent harness")
		store = shortcut.QueryInterface(propsys.IID_IPropertyStore)
		store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID))
		store.Commit()
		shortcut.QueryInterface(pythoncom.IID_IPersistFile).Save(str(link), 0)
	finally:
		pythoncom.CoUninitialize()

def appId() -> str:
	"""Make sure the Daedalus Start Menu shortcut exists and return its app id, or the PowerShell id if that fails."""
	# ponytail: built once; delete Daedalus.lnk to rebuild it after moving the Daedalus folder.
	if START_LINK.is_file():
		return APP_ID

	try:
		windowsLink(START_LINK)
		return APP_ID
	except Exception:
		# Any failure (missing pywin32, COM error, unwritable Start Menu) still shows the toast, labelled PowerShell.
		return POWERSHELL_ID

def shortcuts() -> list[Path]:
	"""The Start Menu (applications menu on Linux) and desktop shortcuts that Install creates."""
	if sys.platform == "win32":
		from win32com.shell import shell, shellcon

		# The shell knows the real desktop, including one moved into OneDrive.
		return [START_LINK, Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0), "Daedalus.lnk")]
	home: Path = Path.home()
	desktop: Path = home / "Desktop"
	if shutil.which("xdg-user-dir"):
		found: str = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5, check=False).stdout.strip()
		desktop = Path(found) if found else desktop
	return [home / ".local" / "share" / "applications" / "daedalus.desktop", desktop / "daedalus.desktop"]

def installed() -> bool:
	try:
		return all(link.is_file() for link in shortcuts())
	except Exception:
		return True  # ponytail: cannot tell where shortcuts go, so offer no Install button.

def install() -> None:
	"""Create whichever shortcuts are missing. Raises on failure."""
	for link in shortcuts():
		if link.is_file():
			continue
		link.parent.mkdir(parents=True, exist_ok=True)
		if sys.platform == "win32":
			windowsLink(link)
			continue
		link.write_text(f'[Desktop Entry]\nType=Application\nName=Daedalus\nComment=Coding agent harness\nExec="{sys.executable}" "{ROOT / "daedalus.py"}"\nPath={ROOT}\nIcon={ICON}\nTerminal=false\nCategories=Development;\n', encoding="utf-8")
		link.chmod(0o755)
		if shutil.which("gio"):
			# GNOME asks before running a desktop launcher unless it is marked trusted.
			subprocess.run(["gio", "set", str(link), "metadata::trusted", "true"], capture_output=True, timeout=5, check=False)

def send(title: str, message: str) -> None:
	"""Show one notification, waiting for the notifier. Raises ValueError when none can be shown."""
	global _last
	title = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", title).split())[:64] or "Daedalus"
	message = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", message).split())[:240]
	if not message:
		raise ValueError("Provide a notification message.")

	with _lock:
		now: float = time.monotonic()
		# ponytail: one shared 10 second throttle stops a looping model from flooding the screen; per-chat limits if it bites.
		if now - _last < 10:
			raise ValueError("A notification was shown moments ago. Wait before sending another.")
		_last = now

	environment: dict[str, str] = dict(os.environ, DAEDALUS_TOAST_TITLE=title, DAEDALUS_TOAST_TEXT=message)
	if sys.platform == "win32":
		command: list[str] = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _TOAST]
		environment["DAEDALUS_TOAST_APP"] = appId()
	elif shutil.which("notify-send"):
		command = ["notify-send", "--app-name=Daedalus", "--icon=" + str(ICON), title, message]
	else:
		raise ValueError("No desktop notifier found. Install notify-send (libnotify) to enable notifications.")

	try:
		completed: subprocess.CompletedProcess = subprocess.run(command, env=environment, capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
	except (OSError, subprocess.SubprocessError) as error:
		raise ValueError("The notifier could not start.") from error
	if completed.returncode != 0:
		raise ValueError("The notifier failed. Notifications may be turned off in system settings.")
