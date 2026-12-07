"""Launch Daedalus or expose its original Python API to existing callers."""
import ctypes
import tkinter as tk
from pathlib import Path

from core import server as localServer
from core.config import HERE, IS_WINDOWS
from tools import _logs
from ui.window import Launcher

def __getattr__(name: str) -> object:
	# The selected port can change after startup.
	if name == "BASE_URL":
		return localServer.BASE_URL
	raise AttributeError(name)

if __name__ == "__main__":
	_logs.start(Path(HERE, "logs"))
	if IS_WINDOWS:
		ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Daedalus")  # Taskbar shows our icon, not Python's
		# One copy only: a second fights the first over the Ctrl+Alt+F12 hotkey, the local server and the chat files.
		kernel: ctypes.WinDLL = ctypes.WinDLL("kernel32", use_last_error=True)
		instance: int = kernel.CreateMutexW(None, False, "Local\\Daedalus")
		if ctypes.get_last_error() == 183:
			user: ctypes.WinDLL = ctypes.windll.user32
			existing: int = user.FindWindowW("TkTopLevel", "Daedalus")
			if existing:
				if user.IsIconic(existing):
					user.ShowWindow(existing, 9)
				user.SetForegroundWindow(existing)
			raise SystemExit
	else:
		import fcntl

		lock = open(Path(HERE, "logs", "daedalus.lock"), "w")
		try:
			fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except OSError:
			raise SystemExit("Daedalus is already running.")
	window: tk.Tk = tk.Tk()
	def callbackError(kind: type, error: BaseException, trace: object) -> None:
		_logs.record("errors", "Tk callback failed", error)
		tk.Tk.report_callback_exception(window, kind, error, trace)

	window.report_callback_exception = callbackError
	Launcher(window)
	_logs.record("daedalus", "Interface ready")
	window.mainloop()
else:
	# Keep existing imports from daedalus working while the app uses the individual modules.
	import base64
	import hashlib
	import http.client
	import io
	import json
	import mimetypes
	import os
	import queue
	import re
	import shlex
	import shutil
	import socket
	import struct
	import subprocess
	import sys
	import tarfile
	import tempfile
	import threading
	import time
	import urllib.request
	from urllib.parse import quote, unquote, urlsplit
	import webbrowser
	import zipfile
	from collections.abc import Callable
	from datetime import datetime
	from tkinter import ttk
	from typing import BinaryIO
	from PIL import Image, ImageDraw, ImageOps, ImageTk
	from tools import _desktop, _plugin_turn, _plugin_ui, _plugins, coding_tools
	from tools._goal import Goal
	from tools.agents._team import Team
	from chat.attachments import attachmentPreview, imageDataUrl
	from chat.conversations import chatTitle, loadConversations, nowIso
	from chat.generation import chatServices, streamChat
	from chat.memory import COMPACT_KEEP, IMAGE_TOKENS, PREFERENCE_RE, PRIVATE_RE, SUMMARY_PROMPT, apiMessages, chatTokens, compactCut, projectNotes, summarize, summaryOf
	from chat.providers import cliAnswer, cliCommand, cliError, cliModels, cliPrompt, endTree, openConsole
	from core.config import AUTO_PRESET, CLI_INSTALL, CLI_LOGIN, CLI_PREAMBLE, CLI_SECONDS, CLI_SHAPES, COMMON_ARGS, CONV_DIR, DEFAULTS, EventQueue, FULL_GPU_ARGS, IMAGE_PATTERNS, KV_TYPES, LLAMA_DIR, LOCAL_MODEL, LOCAL_PROVIDER, LOW_VRAM_ARGS, MODEL_REPOS, MTP_ARGS, NO_MMPROJ, NO_WINDOW, OLD_LOCAL_MODEL, PRESETS, PROJECTS_PATH, SERVER_NAME, SETTINGS_PATH, SPLIT_RE, UI_FONT, loadSettings, saveSettings, validComponent, writeJson
	from core.downloads import DOWNLOAD_ATTEMPTS, download, downloadOnce
	from core.models import GGUF_SIZES, ensureModel, ggufContextLength, hfHeaders, isMmproj, missingModel, modelChoices, parseRepo, repoDir, repoFiles, safeFiles, skipGgufValue, splitParts
	from core.server import BENCH_PROMPTS, benchmarkLine, ensureLlama, findServer, freePort, llamaAssets, postJson, probeSpeed, releaseAssets, serverArgs, serverContext, serverReady, setPort, sha256File
	from core.system import MemoryStatus, SYSTEM, describeSystem, detectLinux, detectSystem, detectWindows, recommendPreset, runText
	from core.updater import KEEP_ON_UPDATE, REVISION_PATH, UPDATE_REPO, checkForUpdate, githubJson, installRevision, latestRevision, localRevision, revisionZip
	from ui.theme import EDGE, INLINE_RE, MONO_FONT, MUTED, PANEL, SHELL, TEXT, WORKSPACE, insertMarkdown, roundedPanel
