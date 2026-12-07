@echo off
rem Daedalus for Windows. The first start installs Python (with winget) if it is missing, then the packages in tools\requirements.txt and Playwright's Chromium.
rem They install again only when tools\requirements.txt changes.
setlocal
cd /d "%~dp0"
set "PYW="
for /f "delims=" %%p in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%p"
if not defined PYW if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if not defined PYW (
	echo Python is missing. Installing Python 3.12 with winget...
	winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
	set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
)
set "PY=%PYW:pythonw.exe=python.exe%"
if not exist "%PY%" goto nopython
"%PY%" -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 || goto nopython
fc /b tools\requirements.txt temp\requirements.installed >nul 2>&1 || call :install || goto failed
start "" "%PYW%" "%~dp0daedalus.py"
exit /b 0

:install
echo Installing the Python packages Daedalus needs. The first time takes a few minutes...
"%PY%" -m pip install --disable-pip-version-check -r tools\requirements.txt || exit /b 1
"%PY%" -m playwright install chromium || exit /b 1
if not exist temp mkdir temp
copy /y tools\requirements.txt temp\requirements.installed >nul
exit /b 0

:nopython
echo Daedalus needs Python 3.10 or newer with Tk. Install it from https://www.python.org and start Daedalus again.
pause
exit /b 1

:failed
echo The Python packages could not be installed. Check the messages above, then start Daedalus again.
pause
exit /b 1
