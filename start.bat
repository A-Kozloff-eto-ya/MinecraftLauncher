@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto dependencies
where py >nul 2>&1
if errorlevel 1 goto python_exe
py -3 -m venv .venv
if errorlevel 1 goto setup_error
goto dependencies

:python_exe
where python >nul 2>&1
if errorlevel 1 goto missing_python
python -m venv .venv
if errorlevel 1 goto setup_error

:dependencies
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3, 11)" >nul 2>&1
if errorlevel 1 goto missing_python
".venv\Scripts\python.exe" -c "import tkinter, certifi, minecraft_launcher_lib, webview; from tkinterdnd2 import TkinterDnD; from PIL import ImageTk; from importlib.metadata import version; assert version('minecraft-launcher-lib') == '8.0' and version('tkinterdnd2') == '0.7.0' and version('rarfile') == '4.2' and version('pywebview') == '6.2.1'" >nul 2>&1
if not errorlevel 1 goto launch
echo Installing launcher dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto setup_error
".venv\Scripts\python.exe" -c "import tkinter"
if errorlevel 1 goto setup_error

:launch
if /i "%~1"=="legacy" goto legacy
if /i "%~1"=="debug" goto debug
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0desktop.py"
exit /b 0

:debug
".venv\Scripts\python.exe" desktop.py
if errorlevel 1 goto setup_error
exit /b 0

:legacy
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py"
exit /b 0

:missing_python
echo Install Python 3.11 or later for Windows with Tcl/Tk support.
pause
exit /b 1

:setup_error
echo Setup failed. Check your Python installation and network connection.
pause
exit /b 1
