@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%~dp0bin;%~dp0replay_app;%PATH%"
echo ============================================================
echo   TRPG-Replay Studio IDE (Python + Rust Native Desktop)
echo   已开启单入口启动模式：主界面将自动托管本地 TTS 与模型载入
echo ============================================================
if exist "%~dp0.venv_app\Scripts\pythonw.exe" (
    start "" "%~dp0.venv_app\Scripts\pythonw.exe" "%~dp0studio_server\desktop.py"
) else if exist "%~dp0.venv_app\Scripts\python.exe" (
    "%~dp0.venv_app\Scripts\python.exe" "%~dp0studio_server\desktop.py"
) else (
    echo [错误] 未找到 .venv_app 虚拟环境，请先配置运行环境或运行 setup_env.bat
    pause
)
