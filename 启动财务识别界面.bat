@echo off
setlocal EnableExtensions
cd /d "%~dp0"

where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "launch_gui.pyw"
    exit /b 0
)

where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw "launch_gui.pyw"
    exit /b 0
)

where python >nul 2>nul
if not errorlevel 1 (
    echo Starting GUI with python...
    python "launch_gui.py"
    if errorlevel 1 (
        echo.
        echo GUI failed to start. Check the error above or gui_launcher_error.log.
        pause
    )
    exit /b %errorlevel%
)

echo Python was not found in PATH.
echo Install Python and try again.
pause
