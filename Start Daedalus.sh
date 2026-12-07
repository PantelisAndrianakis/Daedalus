#!/usr/bin/env bash
# Daedalus for Linux. The first start installs Python with Tk and venv through apt, dnf or pacman if they are missing (asking for sudo),
# then the packages in tools/requirements.txt and Playwright's Chromium into .venv. They install again only when tools/requirements.txt changes.
# A venv, because Debian and Ubuntu refuse pip installs into the system Python.
cd "$(dirname "$0")" || exit 1
if ! python3 -c "import sys, tkinter, venv; sys.exit(sys.version_info < (3, 10))" 2>/dev/null; then
	echo "Installing Python 3 with Tk..."
	if command -v apt-get >/dev/null; then
		sudo apt-get install -y python3 python3-tk python3-venv
	elif command -v dnf >/dev/null; then
		sudo dnf install -y python3 python3-tkinter
	elif command -v pacman >/dev/null; then
		sudo pacman -S --needed --noconfirm python tk
	fi
	if ! python3 -c "import sys, tkinter, venv; sys.exit(sys.version_info < (3, 10))" 2>/dev/null; then
		echo "Daedalus needs Python 3.10 or newer with Tk and venv. Install them, then start Daedalus again."
		exit 1
	fi
fi
if [ ! -x .venv/bin/python ]; then
	python3 -m venv .venv || exit 1
fi
if ! cmp -s tools/requirements.txt .venv/requirements.installed; then
	echo "Installing the Python packages Daedalus needs. The first time takes a few minutes..."
	.venv/bin/python -m pip install --disable-pip-version-check -r tools/requirements.txt || exit 1
	.venv/bin/python -m playwright install chromium || exit 1
	cp tools/requirements.txt .venv/requirements.installed
fi
nohup .venv/bin/python daedalus.py >/dev/null 2>&1 &
