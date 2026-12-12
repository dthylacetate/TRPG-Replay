@echo off
chcp 65001 >nul
cd /d "%~dp0\replay_app"
set "PATH=%~dp0\bin;%PATH%"

if exist "%~dp0\.venv_app\Scripts\python.exe" (
    set "PY_EXE=%~dp0\.venv_app\Scripts\python.exe"
) else (
    set "PY_EXE=python"
)

"%PY_EXE%" gui.py
pause
