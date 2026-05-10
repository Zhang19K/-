@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title Financial Report System - Web UI Launcher
cd /d "%~dp0"

set "APP_URL=http://127.0.0.1:5050/"
set "STDOUT_LOG=%~dp0web_ui_stdout.log"
set "STDERR_LOG=%~dp0web_ui_stderr.log"
set "PYTHON_CMD=python"
set "MAX_RETRIES=20"

call :check_python || goto python_missing
call :check_existing_service
if "%ERRORLEVEL%"=="0" goto existing_service
if "%ERRORLEVEL%"=="2" goto port_conflict

break > "%STDOUT_LOG%"
break > "%STDERR_LOG%"

echo Starting Financial Report Web UI...
echo URL: %APP_URL%
echo Logs:
echo   %STDOUT_LOG%
echo   %STDERR_LOG%
echo.

start "Financial Report Web UI" /b "%~dp0web_ui_runner.cmd"

for /L %%I in (1,1,%MAX_RETRIES%) do (
    call :check_existing_service
    if "!ERRORLEVEL!"=="0" goto service_ready
    timeout /t 1 >nul
)

goto service_not_ready

:service_ready
start "" "%APP_URL%"
echo Web UI is running.
echo If the browser did not open automatically, open this URL manually:
echo   %APP_URL%
echo.
echo Keep this window open while using the Web UI.
echo Closing this window will stop the Web UI service.
echo Press Ctrl+C to stop the service.
echo.
goto monitor_service

:monitor_service
timeout /t 2 >nul
call :check_existing_service
if "%ERRORLEVEL%"=="0" goto monitor_service

echo The Web UI service is no longer responding.
echo Check the log files above, then run this launcher again if needed.
echo.
pause
exit /b 1

:existing_service
echo A compatible Web UI service is already running.
echo URL: %APP_URL%
echo Opening the browser now...
start "" "%APP_URL%"
echo.
pause
exit /b 0

:port_conflict
echo Port 5050 is already being used by another program.
echo Close the program using port 5050 and try again.
echo If this is your existing Web UI instance, open:
echo   %APP_URL%
echo.
pause
exit /b 1

:python_missing
echo Python was not found in PATH.
echo Install Python or add it to PATH, then run this launcher again.
echo Backup command: python launch_web_ui.py
echo.
pause
exit /b 1

:service_not_ready
echo The Web UI did not become ready in time.
echo Check these log files for errors:
echo   %STDOUT_LOG%
echo   %STDERR_LOG%
echo Common causes: Python, port 5050, missing dependencies.
echo.
pause
exit /b 1

:check_python
where %PYTHON_CMD% >nul 2>nul
if errorlevel 1 exit /b 1
exit /b 0

:check_existing_service
powershell -NoProfile -Command ^
  "$ProgressPreference='SilentlyContinue';" ^
  "try {" ^
  "  $resp = Invoke-WebRequest -UseBasicParsing '%APP_URL%' -TimeoutSec 2;" ^
  "  if ($resp.Content -like '*source_files*' -and $resp.Content -like '*source_folder_files*' -and $resp.Content -notlike '*input_dir*') { exit 0 }" ^
  "  exit 2" ^
  "} catch {" ^
  "  exit 1" ^
  "}" >nul 2>nul
exit /b %ERRORLEVEL%
