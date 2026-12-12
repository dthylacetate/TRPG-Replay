@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PATH=%~dp0bin;%~dp0replay_app;%PATH%
start "" "%~dp0.venv_app\Scripts\pythonw.exe" "%~dp0studio_server\desktop.py"
