@echo off
chcp 65001 >nul
cd /d "%~dp0\..\replay_app"
set "PATH=%CD%\..\bin;%PATH%"

if exist "..\.venv_app\Scripts\python.exe" (
    set "PY_EXE=..\.venv_app\Scripts\python.exe"
) else (
    set "PY_EXE=python"
)

"%PY_EXE%" gui.py
pause
