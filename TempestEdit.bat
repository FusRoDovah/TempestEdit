@echo off
rem Starts TempestEdit from source. The first start installs the dependencies.
cd /d "%~dp0"
if not exist ".venv\.ready1" (
    echo Installing dependencies, this takes a moment...
    if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || goto failed
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
    echo ok> ".venv\.ready1"
)
start "" ".venv\Scripts\pythonw.exe" -m tempestedit
exit /b 0

:failed
echo.
echo Setup failed. The messages above show the reason.
echo Python 3.11 or newer is required: https://www.python.org/downloads/
pause
exit /b 1
