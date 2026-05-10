@echo off
setlocal
cd /d "%~dp0"
python launch_web_ui.py 1>>"%~dp0web_ui_stdout.log" 2>>"%~dp0web_ui_stderr.log"
