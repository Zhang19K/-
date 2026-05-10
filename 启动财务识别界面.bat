@echo off
setlocal
cd /d "%~dp0"

where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0launch_gui.pyw"
    exit /b 0
)

where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw "%~dp0launch_gui.pyw"
    exit /b 0
)

where python >nul 2>nul
if not errorlevel 1 (
    echo 正在使用 python 启动图形界面...
    python "%~dp0launch_gui.py"
    if errorlevel 1 (
        echo.
        echo 图形界面启动失败，请检查上面的错误信息。
        pause
    )
    exit /b %errorlevel%
)

echo 未找到 Python 运行环境。
echo 请先确认 python 或 pythonw 已安装并加入 PATH。
pause
